# Hair Swap

A Mac app that swaps hair between two people. Drop a photo of each person and it gives each one the other's hairstyle.

- Only head hair moves. Beards and glasses stay with their owners.
- The output is full resolution.
- Everything runs on your Mac. The app opens no network connections or server ports, and photos never leave the machine.

Apple Silicon Macs only (M1 or newer).

## Install (download)

1. Open the repo's **Releases** page and download `Hair-Swap-mac-arm64.zip` (about 530 MB). It's under the latest release, or at `https://github.com/break7533/hair-swapie/releases/latest/download/Hair-Swap-mac-arm64.zip`.
2. Unzip it and move **Hair Swap.app** to **Applications**.
3. The app isn't notarized by Apple, so macOS blocks the first launch. Run this once in Terminal:
   ```sh
   xattr -dr com.apple.quarantine "/Applications/Hair Swap.app"
   ```
   Or try to open the app once, then go to **System Settings → Privacy & Security** and click **Open Anyway**.
4. Open Hair Swap. The first start takes a little longer while the engine warms up.

## Install (from source)

Needs Python 3.12 and Node.js (`brew install python@3.12 node`).

```sh
git clone https://github.com/break7533/hair-swapie.git
cd hair-swapie
./setup.sh
```

This builds `dist/Hair Swap-darwin-arm64/Hair Swap.app`. That build uses this folder's `.venv`, `engine/` and `models/`, so leave the folder where it is. If you move it, run `./setup.sh` again.

## Use

1. Drop a photo on **Person 1** and one on **Person 2**, or drop both at once. The swap starts automatically and takes a few seconds.
2. Hold a result to see the original.
3. Use **Save…** to export PNG or JPEG, or **Show in Finder** to see the file.

| Build | Results | Engine log |
| --- | --- | --- |
| Download | `~/Pictures/Hair Swap/<timestamp>/` | `~/Library/Logs/Hair Swap/engine.log` |
| From source | `results/<timestamp>/` | `results/engine.log` |

Works best with:
- front-facing photos where the whole head is visible;
- no hats and no hands near the head;
- JPG, PNG, WebP or BMP files. HEIC isn't supported, so export as JPG first.

## How it works

`engine/` is the Python engine. The Electron app starts it in the background and talks to it over stdin/stdout as JSON lines.

1. **Find faces.** MediaPipe Face Landmarker finds the face.
2. **Segment.** MediaPipe Selfie Multiclass splits hair, face skin and accessories (glasses).
3. **Crop.** A square head crop is processed at 512 px.
4. **Transfer.** The other person's hair is aligned with a thin-plate-spline warp on face landmarks, matted with PyMatting and colour-matched.
5. **Remove old hair.** Hair that is no longer needed is removed with LaMa inpainting.
6. **Paste back.** Only the pixels that changed are pasted into the full-resolution photo.

Short hair onto long hair switches to a "shell" mode: the whole upper head (hair, scalp, ears) moves over, and the face, beard and glasses are kept.

## Develop

```sh
cd app && npm start                     # run from source (uses ../.venv)
cd app && npm run package               # rebuild the from-source app in dist/
./release.sh                            # self-contained app + dist/Hair-Swap-mac-arm64.zip
.venv/bin/python engine/server.py --once a.jpg b.jpg out_dir    # engine only, no UI
.venv/bin/python scripts/engine_tests.py a.jpg b.jpg            # robustness cases
scripts/bundle_install_test.sh a.jpg b.jpg                      # fresh-install test of the release zip
```

`release.sh` does the following:
1. Downloads a pinned, checksummed standalone Python.
2. Installs `requirements.txt` into it and trims it.
3. Packages it with the engine and models inside the app.
4. Ad-hoc signs and zips the result.

To publish: `gh release create vX.Y.Z dist/Hair-Swap-mac-arm64.zip`.

## Limits

- New hair is generated at 512 px around the head, so it looks softer than the rest of a very high-resolution photo.
- The background behind removed hair is invented by the inpainting model.
- Heads turned more than about 20° give weaker results. So do heads cut off by the photo edge; the app warns about those.

## License

The code is MIT; see `LICENSE`. The models and bundled runtime have their own licenses, listed in `THIRD_PARTY_NOTICES.md`.

Use this with photos of people who agreed to it.
