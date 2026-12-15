# Blighter Restrictor: privacy policy

Last updated: 15 December 2026. Applies to Blighter Restrictor 1.4.7 and later, on Windows and Linux, including the version from the Microsoft Store.

## In short

Blighter Restrictor collects information about a child's web use so that their parent can see it and set limits. That information stays on your own computers: the child's PC and the parent's PC. **None of it is sent to me (the developer), to Sumtrol, or to anyone else.** There are no accounts, no adverts, no analytics and no tracking.

## Who is responsible

Blighter Restrictor is written and published by Ian Packer, an individual developer. Because the app never sends me any data, the parent who installs and uses it is in charge of the information it collects on their own computers.

## What the app collects and where it is kept

**On the child's PC** (the "child component"):

- **Web activity:** for each website visited, the time, the site's name (for secure HTTPS sites only the name, never the page or its contents), whether it was allowed or blocked, and how much data was transferred. It is recorded by the Squid web filter on that PC. On Windows the log starts afresh each day and the last 14 days are kept. On Ubuntu, the system's normal Squid log rotation applies.
- **Settings:** the allow and block lists, the Controls settings (Filtered, Block all or Open all), the login times and the clock settings.
- **A record of the app's own actions**, such as warnings shown, lock-outs, log-outs and clock corrections, so the parent can check what happened.
- **Nothing else:** no passwords typed by the child, no messages, no screenshots, no keystrokes, no location and no file contents.

**On the parent's PC** (the parent app):

- **The list of children's PCs:** a name you choose, the PC's network address, the admin account name and the PC's security key (SSH identity). On Windows this is in `%APPDATA%\BlighterRestrictor` (for the Microsoft Store version, Windows keeps it in that app's own private copy of this folder); on Linux in `~/.config/blighter-restrictor`.
- **The admin passwords** for those PCs, kept in your system's own password store (Windows Credential Manager, or the Linux keyring), not in a plain file.
- **Your app settings**, such as text size and the last filter lists.
- **Web activity** read from a child's PC is kept in the app's memory only while it is open. It is not saved on the parent's PC.

## How the information moves

Blighter Restrictor is designed for, and should only be used on, a **private home network** behind a home router, with the parent's PC and the children's PCs on the same network.

The parent app reads information from the child's PC, and sends settings to it, over **SSH**, an encrypted connection, directly between the two PCs on your home network. To find a child's PC whose network address has changed, the parent app looks for it on your home network only. No part of the app sends personal information over the internet; the only internet connection it makes itself is the child PC asking a time server for the correct time.

## Who can see it

- **The parent**, using the parent app with the child PC's admin password.
- **Anyone with administrator access to the child's PC**, who can read the files Blighter keeps there.
- **Not the developer, not Sumtrol and not Microsoft.** I can't see, access or recover any of it.

## Your control over it

- You decide which PCs are monitored, and you can change the filters, Controls and login times at any time.
- **Removing the child component** from a child's PC (Windows: Settings → Apps; Ubuntu: `sudo blighter-setup --remove` or `sudo apt remove blighter-child`) deletes Blighter's settings there and puts the PC's own settings back. It also offers to delete the web activity log (the default is yes). If you keep it, it stays until you delete it (Windows: `C:\Squid\var\log\squid`; Ubuntu: `/var/log/squid`).
- **Removing a child** in the parent app deletes that PC's entry and its stored password. Uninstalling the parent app removes the app. Its settings folder (above) can be deleted to remove the list of children.

## Children

The app is designed for parents and guardians monitoring their own children's PCs. Please tell your children that their web use is recorded and limited, and why. Only use it on PCs you own or are responsible for.

## The website and downloads

This policy covers the app itself. Downloads are hosted on GitHub, and the Microsoft Store version is delivered by Microsoft; their own privacy terms apply to those services. The software.sumtrol.uk website uses no analytics or tracking cookies (it only remembers your light/dark choice in your own browser). The optional Ko-fi donation button loads from Ko-fi.

## Changes

If a future version collects anything new, or sends anything off your computers, this policy will be updated first, and the change noted here with its date.

## Contact

Questions or concerns: email ianp5@pm.me, or open an issue at https://github.com/ianp5uk/blighter-restrictor/issues.
