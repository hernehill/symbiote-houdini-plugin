# Symbiote Chat for Houdini

A Houdini panel that opens Symbiote chat inside Houdini, with local scene tools.

Download the latest release: <https://github.com/symbiote-labs/symbiote-houdini-plugin/releases/latest>

Each release has two files: `symbiote-houdini-plugin-X.Y.Z.zip` and its `.zip.sha256` checksum.

## Requirements

- Houdini 22.0 or newer.
- The `symbiote` CLI, version 2.9.0 or newer. Install it the usual way:
  <https://github.com/symbiote-labs/symbiote-cli-dist>. Sign in with `symbiote login` first.
- The panel finds `symbiote` on your PATH, plus `/opt/homebrew/bin`, `/usr/local/bin` and
  `~/.local/bin` (Houdini started from the Dock does not inherit your shell PATH).
  If the CLI lives somewhere else, set the `SYMBIOTE_CLI` environment variable to the full path
  of the executable before Houdini starts. The panel uses that path as is and skips the search.

Windows and Linux are untested. macOS is the supported platform for now.

## Install or upgrade

1. Download `symbiote-houdini-plugin-X.Y.Z.zip` and `symbiote-houdini-plugin-X.Y.Z.zip.sha256`
   from the latest release.
2. Check the download.
   - macOS or Linux, in the folder that holds both files:
     `shasum -a 256 -c symbiote-houdini-plugin-X.Y.Z.zip.sha256`
   - Windows PowerShell: run
     `(Get-FileHash symbiote-houdini-plugin-X.Y.Z.zip).Hash -eq (Get-Content symbiote-houdini-plugin-X.Y.Z.zip.sha256).Split(' ')[0]`
     and expect `True`.
3. Find your packages folder. In Houdini, open Windows > Python Shell and run:
   `hou.text.expandString("$HOUDINI_USER_PREF_DIR/packages")`
   Create the folder if it does not exist. Use that path wherever `<packages>` appears below.
4. Install. The same command upgrades an existing install.
   - macOS or Linux:
     `rm -rf "<packages>/symbiote_chat" "<packages>/symbiote_chat.json" && unzip -o <zip> -d "<packages>"`
   - Windows PowerShell:
     `Remove-Item -Recurse -Force "<packages>\symbiote_chat","<packages>\symbiote_chat.json" -ErrorAction SilentlyContinue; Expand-Archive -Force <zip> "<packages>"`
5. Restart Houdini and add the Symbiote Chat pane. The panel's bottom bar shows "Symbiote Chat X.Y.Z".

Do not double-click the zip, and do not unzip it into a subfolder of `packages`. Houdini ignores a
package file inside a subfolder. `symbiote_chat.json` must sit directly in `<packages>`.

Install one copy only. If one copy is in your personal packages folder and another is in a shared
folder on `HOUDINI_PACKAGE_DIR`, Houdini loads both, because they are different folders. Remove
the extra one.

## Studio install (one shared copy)

A studio can install one copy for every artist instead of one per person.

1. Pick a folder every artist can read, for example `/studio/houdini/packages`. Any name
   works. If the studio already sets `HOUDINI_PACKAGE_DIR`, use that folder.
2. Extract the zip into it once, with the remove-then-extract command from step 4 of
   "Install or upgrade", using that folder as `<packages>`. Upgrade and uninstall the same
   way, against the same folder.
3. Set `HOUDINI_PACKAGE_DIR` to that folder for every artist before Houdini starts: in each
   artist's `houdini.env` (`HOUDINI_PACKAGE_DIR = "/studio/houdini/packages"`) or in the
   studio's launcher.

Artists who get the shared copy must not also install a personal one (see "Install one copy
only" above).

## Uninstall

Run the remove half of the install command, then restart Houdini.

- macOS or Linux:
  `rm -rf "<packages>/symbiote_chat" "<packages>/symbiote_chat.json"`
- Windows PowerShell:
  `Remove-Item -Recurse -Force "<packages>\symbiote_chat","<packages>\symbiote_chat.json" -ErrorAction SilentlyContinue`
