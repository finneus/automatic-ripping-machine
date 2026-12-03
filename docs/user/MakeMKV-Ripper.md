# MakeMKV in the ARM v3 ripper

The ripper container builds MakeMKV from the upstream signed source tarballs in a multistage Dockerfile. No license is bundled in the image — every container needs a working `app_Key` at runtime, which is what `update_key.sh` provides.

## Setting the key

`update_key.sh` runs once before every rip (see [When the beta key rotates](#when-the-beta-key-rotates) below) and picks one of two sources each time, in precedence order:

1. **Key configured in the UI** *(recommended)* — set the MakeMKV key in **Config → MakeMKV key** (`Config.makemkv_key`). The ripper fetches it from the backend at the top of each rip and injects it into `update_key.sh` as `MAKEMKV_KEY`. It survives a recreate and can be changed without a restart. Any value MakeMKV accepts: a purchased perma-key or a beta you grabbed yourself.
2. **Scraped monthly beta key** — leave the UI key blank. The script scrapes the current month's beta from the public MakeMKV forum thread (`https://forum.makemkv.com/forum/viewtopic.php?f=5&t=1053`) and writes that. This is the same approach v2 has shipped for years; no MakeMKV terms are violated as long as the beta key is openly published there. The scrape is brittle (the forum sits behind Cloudflare and rate-limits / 525s under load); operators hitting that should switch to path 1.

The backend spawns each ripper with a fixed environment (`ripper_manager.container_spec`) that has no `MAKEMKV_KEY`, so setting it in `~/arm/.armctl/.env` or the compose file has no effect. `update_key.sh` still honours a `MAKEMKV_KEY` in its own environment, which is how the UI key reaches it.

The key path is `/home/arm/.MakeMKV/settings.conf` inside the container. The Dockerfile pre-creates the directory and chowns it to UID 1000; the shared entrypoint chowns again on `PUID` changes.

`/home/arm/.MakeMKV` is a named Docker volume, one per ripper (`<ripper-name>-makemkv`). It keeps what MakeMKV downloads, above all the keys of every UHD disc it has opened (in `_private_data.tar`), when the backend recreates the ripper after an image update or a settings change. Without it the first UHD disc after every recreate pays the slow first scan again (several minutes, which can overrun the scan timeout). Docker seeds a new volume from the image; the key, keydb and SDF refreshes keep it current after that. Unenrolling a drive leaves its volume in place (a few MB); re-enrolling the same drive reuses it, and `docker volume rm <ripper-name>-makemkv` removes it.

The image ships a Java runtime, so MakeMKV can run a Blu-ray's BD-J menu code. On discs with decoy playlists (dozens of near-identical playlists, some longer than the film) it uses that to find the real film and comments it `FPL_MainFeature`. The main-feature preset follows that pick instead of taking the longest title.

Many UHDs carry the film once per language group: the same length and audio, but the opening text and credits translated. When TheDiscDB is enabled and the film is identified, the main-feature preset keeps the variant that plays the clips TheDiscDB marks as the film's main movie on any release of it (MakeMKV's segment map, e.g. `55,56`), so a pressing TheDiscDB has no entry for still gets the original. Without such a match the audio-language preference decides, as before. When nothing tells the variants apart (no TheDiscDB match, same audio and title languages, only a few bytes' difference), the review countdown is paused instead of ripping a guess: the job log names the variants, and the track list shows each one's playlist, audio and subtitles so you can pick one and start the rip.

## Verifying the key after start

Ripper containers are named `arm-ripper-<serial>-<id>` and carry the label `arm.drive_id`:

```sh
docker ps --filter label=arm.drive_id --format '{{.Names}}'
docker exec <ripper-name> grep app_Key /home/arm/.MakeMKV/settings.conf
```

If the file is missing or has no `app_Key` line, check the ripper logs for `update_key:` output — the script logs whether it used the configured key (`using MAKEMKV_KEY from env`) or scraped, and prints a warning if the scrape returned nothing.

## When the beta key rotates

The free beta key rotates roughly monthly. The ripper's `JobController` runs `update_key.sh` at the top of each disc's pipeline — before the makemkvcon scan probe, and again before a crash-resumed rip (which skips the scan). This is the v3 port of v2's `prep_mkv`; see [`makemkv_key.py`](https://github.com/automatic-ripping-machine/automatic-ripping-machine/blob/main/services/ripper/arm_ripper/makemkv_key.py). A container left up across a key rotation therefore self-heals on the next disc — no restart needed. (Earlier v3 builds scraped only at container boot; that boot-time hook was dropped once the per-rip refresh covered every run.)

The per-rip refresh is non-fatal: a transient forum-scrape failure leaves the existing key in place and lets makemkvcon proceed (it surfaces a genuinely dead key downstream as `App key incorrect` or, for binary expiry, `MSG:5021`). When a key is configured in the UI, the script writes that key instead of scraping, so there is no forum traffic per rip. A backend lookup error while fetching the UI key is also non-fatal — the ripper falls back to the scrape rather than blocking the rip.

## Failure modes

- **Forum scrape returns nothing** — the script logs the scrape failure and exits 0; `settings.conf` keeps whatever key was there. Existing discs with the previous key continue to work; new MakeMKV releases may eventually invalidate the cached key.
- **The configured key is malformed** — MakeMKV rejects it on first scan. Symptom is a `makemkvcon` exit code with `App key incorrect` in the logs. Correct it in **Config → MakeMKV key**; the next rip picks it up.
- **Binary itself is expired (MSG:5021 "application version is too old")** — MakeMKV beta binaries carry a hard 60-day kill-switch from their release date. *No* registration key overrides this; the binary refuses to do protected-disc work before it even checks `settings.conf`. When upstream is between releases (binary expired, no newer source tarball published yet on <https://www.makemkv.com/download/>) the only fix is to wait for the next beta. Symptom: every `makemkvcon` invocation emits `MSG:5021,131332,1,"This application version is too old…"` and exits before any disc work happens, regardless of what key you set. **DVD reads are unaffected** — only operations that need the AACS-gated bits (BD, UHD, AACS-protected DVDs) trip the check. Workaround: rip DVDs as usual; defer BD/UHD work until the next beta drops, then raise `MAKEMKV_VERSION` in `services/ripper/Dockerfile` (the version is pinned, see below) and rebuild the ripper image.
- **MakeMKV 2.0.0 crashes on decrypted Blu-rays (why the version is pinned to 1.18.4)** — `makemkvcon` 2.0.0 segfaults (exit 139) as soon as it opens an *unencrypted* Blu-ray: one with no `AACS` directory, which is every decrypted backup (a DVDFab ISO, an "untouched" BDMV folder). The crash is inside the closed `makemkvcon` binary and does not depend on the key, the community keydb, `sdf.bin`, Java, or the distro (Debian 12 and 13 both crash); 1.18.4 reads the same disc fine. Retail (encrypted) discs may work on 2.0.0. Symptom: the scan logs `makemkvcon exited -11`, the job comes up with no titles, and an ISO / folder rip fails with "MakeMKV found no titles". Upstream reports: <https://forum.makemkv.com/forum/viewtopic.php?t=42469>. The ripper image therefore pins `ARG MAKEMKV_VERSION=1.18.4` (`services/ripper/Dockerfile`); `install_makemkv.sh` fetches a pinned release from makemkv.com's `download/` or `download/old/`, then from the internal mirror (`$MAKEMKV_MIRROR_URL/<version>/`), with the same GPG + sha256 checks. Before raising the pin to a 2.0.x release, re-test a decrypted backup (`makemkvcon -r info file:<folder>/BDMV` should list titles). An empty `MAKEMKV_VERSION` build arg restores "latest from makemkv.com". A pinned release is still subject to the 60-day beta kill-switch above: when 1.18.4 expires, BD reads stop until the pin moves to a fixed 2.0.x.
- **Disc read errors (MSG:2003)** — a scratched or dirty disc makes MakeMKV report `Error '...' occurred while reading '...' at offset '...'` (often `Scsi error - MEDIUM ERROR:L-EC UNCORRECTABLE ERROR`), and the title it was saving can fail with `Failed to save title N to file ...`. The ripper counts the read errors per title, logs the first one at warning in the job log (`makemkvcon read error on title N: ...`), and appends the count and the first error to the failed track's error, e.g. `Failed to save title 0 to file ... (312 disc read errors, first: Error 'Scsi error - ...' occurred while reading '/BDMV/STREAM/00055.m2ts' at offset '...')`. Clean the disc and rip it again; the same offset failing every time points at damage.
- **Scan times out** — `makemkvcon info` did not finish within the drive's scan timeout (300 s by default). Typical cause: a UHD disc while MakeMKV's online disc service does not answer (MakeMKV asks it before it reads a UHD disc), or the slow first scan of a UHD disc. The ripper log shows `SCAN_TIMED_OUT device=... err=makemkvcon timed out after 300.0s`, and no job is created. The scan is not retried: retries are for a drive that reports a disc before its data is readable, which a full timeout already rules out. Check that the ripper reaches the internet, raise the drive's scan timeout if the first UHD scan needs longer, then eject and reinsert the disc.
- **`/home/arm` not writable** — only happens if the container runs with a `PUID` that doesn't own `/home/arm`. The shared entrypoint re-chowns on every boot, but if the directory is bind-mounted from a host with mismatched ownership, fix the host permissions.

## DVD vs BD: where the key matters

Useful asymmetry to remember while debugging:

| Disc type | Needs valid MakeMKV key? | Why |
| --- | --- | --- |
| DVD (CSS or unprotected) | No | CSS support is built into the OSS half of MakeMKV; no per-binary licensing gate. |
| BD (AACS) | Yes | AACS support is shipped in the closed-source `makemkv-bin` blob and gated by registration + binary validity. |
| UHD BD (AACS 2.0) | Yes | Same path; also requires a friendly UHD drive. |
| Audio CD | No | Doesn't touch makemkvcon at all; uses `abcde` + cdparanoia. |

If a fresh-host BD/UHD smoke fails with `MSG:5021` but DVD smokes pass on the same stack, the binary is expired and the only fix is upstream. If both DVD and BD fail, the key is wrong or `settings.conf` isn't being read — see the verify step above.

## Several drives: each makemkvcon stays on its own drive

Every `makemkvcon` run (the scan's `info`, the rip's `mkv`, the `backup`) passes `--noscan`, so it reads only the source it was given. Without it MakeMKV probes every optical drive the container can see when it starts, and a probe of a drive that another ripper is reading can block for minutes: the scan of a disc in an idle drive then runs into its time limit while the other drive rips. The switch is MakeMKV's own ("don't access any media during disc scan").

## What the install scripts do

- [services/ripper/install/install_makemkv.sh](https://github.com/automatic-ripping-machine/automatic-ripping-machine/blob/main/services/ripper/install/install_makemkv.sh) — port of v2's `temp_install_makemkv.sh` (itself derived from tianon/dockerfiles). Scrapes the current MakeMKV version, fetches the GPG-signed `sha256sums.txt`, downloads `makemkv-oss` and `makemkv-bin` tarballs, verifies both, builds OSS, accepts the bin EULA, installs to `/usr/local`. Runs only in the build stage of the Dockerfile; the runtime image just copies the resulting binary and shared libraries.
- [services/ripper/install/update_key.sh](https://github.com/automatic-ripping-machine/automatic-ripping-machine/blob/main/services/ripper/install/update_key.sh) — port of v2's `scripts/update_key.sh`. Idempotent. Run once per disc by the ripper's `JobController` via [`makemkv_key.py`](https://github.com/automatic-ripping-machine/automatic-ripping-machine/blob/main/services/ripper/arm_ripper/makemkv_key.py) — the v3 port of v2's `prep_mkv`. (The shared entrypoint no longer invokes it; it only normalizes `/home/arm/.MakeMKV` ownership so the per-rip refresh can write there.)
