# Symbiote Chat for Houdini

A Houdini panel that opens Symbiote chat inside Houdini, with local scene tools.

Download the latest release: <https://github.com/symbiote-labs/symbiote-houdini-plugin/releases/latest>

Each release has two files: `symbiote-houdini-plugin-X.Y.Z.zip` and its `.zip.sha256` checksum.

## Requirements

- Houdini 22.0 or newer.
- The `symbiote` CLI, new enough for the panel: `symbiote version` must print a `features:`
  line listing `tool-server-token`, `tool-tiers` and `busy-refusal`. Without them the panel turns the tools
  off, names what is missing and says to upgrade the CLI ([Update the CLI](#update-the-cli)). Install it the usual way:
  <https://github.com/symbiote-labs/symbiote-cli-dist>. Sign in with `symbiote login` first.
- The panel finds `symbiote` on your PATH, plus `/opt/homebrew/bin`, `/usr/local/bin` and
  `~/.local/bin` (Houdini started from the Dock does not inherit your shell PATH).
  If the CLI lives somewhere else, set the `SYMBIOTE_CLI` environment variable to the full path
  of the executable before Houdini starts. The panel uses that path as is and skips the search.

Windows and Linux are untested. macOS is the supported platform for now.

## Update the CLI

A CLI installed a while ago is often too old for the panel. Check it in Terminal:

```sh
symbiote version
```

If the `features:` line is missing any of `tool-server-token`, `tool-tiers` or `busy-refusal`,
update it the same way you installed it. If `brew list symbiote` succeeds, it came from Homebrew;
otherwise it came from the install script:

- **Homebrew:**

  ```sh
  brew update && brew upgrade symbiote
  ```

- **The install script:** run it again; it installs the latest release over the old one:

  ```sh
  curl -fsSL https://raw.githubusercontent.com/symbiote-labs/symbiote-cli-dist/main/install.sh | sh
  ```

Then quit and restart Houdini, so the panel picks up the new CLI.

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

## The panel's switches: Imports and Scene changes

Two checkboxes next to the panel's bottom status bar decide what Symbiote may do in your scene.
Read tools (scene summary, node info, viewport capture and framing) are always on.

- **Imports** lets Symbiote import a file into the scene. You confirm each import in Houdini.
- **Scene changes** lets Symbiote create nodes, set parameters, assign materials and delete nodes.
  Off by default.

Your studio decides first: when it has imports or scene changes off, that switch is greyed out and
labelled "turned off for this studio", and you can't turn it on. If the panel can't get the studio's
settings (an older server, or the server is unreachable), it serves read tools only and the status
line says so. A switch you turn off refuses its tools at once. Symbiote's list of your tools catches
up when the panel reconnects, about a second after the change (later while a tool call or a
confirmation is open). When an admin changes the studio's setting, reopen the pane or sign in again
to pick it up.

## Scene changes: what the write tools may do

With "Scene changes" on in the panel, and allowed for the studio, Symbiote can create nodes, set
parameters, assign materials and delete nodes (delete asks you first, every time). One Ctrl-Z
undoes each change. They work only on what this plugin measured in Houdini 22.0: a list of node
types, parameters and menu values that can't carry code or write files. Anything else is refused,
and the refusal says why, for example "<type> isn't on this plugin's list of nodes it may create
for Houdini 22.0".

The line is that Symbiote never runs code it chose. It doesn't stop the studio's own code from
running as a result of a change: deleting a node runs any OnDeleted script your studio installed
for that node type, and changing a node upstream of a digital asset makes Houdini cook that asset,
Python included. Digital assets themselves, and anything inside one, are never changed. So Symbiote
can assign an existing material but can't create one: Houdini 22's shader nodes are digital
assets.

The plugin holds the list for one Houdini major at a time. A newer major turns the write tools off
until the plugin ships a list measured in it, and from then on that plugin's write tools are off in
the older major; a studio running two majors side by side keeps a plugin release for each. Your
studio's own node types (compiled plugins, not digital assets) aren't on the list either. Measuring
them needs a source checkout of the plugin; ask whoever looks after your Symbiote install.

## Uninstall

Run the remove half of the install command, then restart Houdini.

- macOS or Linux:
  `rm -rf "<packages>/symbiote_chat" "<packages>/symbiote_chat.json"`
- Windows PowerShell:
  `Remove-Item -Recurse -Force "<packages>\symbiote_chat","<packages>\symbiote_chat.json" -ErrorAction SilentlyContinue`
