<!--
Blighter Restrictor - README.
Purpose: how the system works, how to install the parent app and the child
component (Ubuntu or Windows PCs), day-to-day use, limits, and how to
build the packages (Linux and Windows).
-->

# Blighter Restrictor 1.4.8

## WHat is it?
Monitor and restrict your children's web access on their Linux or Windows 10/11 PCs.
The parent app (Linux or Windows) connects to each child's PC over the home network to
apply rules (filters) to determine what your child can access. You can see which websites
they visit and you can schedule access times or log them out and shutdown their PC.

![Blighter Restrictor Image](Blocked_V1.4.7.png "Blighter Restrictor")

## Support this project

Blighter Restrictor is free to use currently. If it helps your family, donations are
very welcome and help pay for new features and fixes:

* [Ko-fi](https://ko-fi.com/ianp5) - one-off or regular donations, no account needed
* [GitHub Sponsors](https://github.com/sponsors/ianp5uk) - for GitHub users

## IMPORTANT

This application is supplied free of charge for now and you use it at your own risk. It has
been subject to automated testing and I am using it. That said please
ensure you have backups of any critical information on your device. You should have
this regardless. It is designed to operate on closed networks such as behind a home
router, as such, for convenience, it uses only password security, no MFA etc.

SECURITY
- It is designed to sit on a home network secured behind a home router.
- Ideally your child does not have an admin account on their PC
- It assumes an average child. If you have a genius they will get round the restrictions but if they're
  bright and highly motivated you probably don't need this!

## Problems, feedback & suggestions

I do not promise to respond to everything but please do report problems, make
suggestions and give feedback. You can report them here:

* [Problems, feedback & suggestions](https://github.com/ianp5uk/blighter-restrictor/issues)

## Support
Ad-hoc, reasonable endeavours for free software with individual maintainer.

# Simple Install Instructions
Comprehensive docs later. You need a bit of IT / PC knowledge for these:

#### ** You need to allocate an hour+ to set this up. **

This is the simplest way to install (Possible remotely via CLI, info later).

The app has 2 parts; a child app (server) and a parent app (client / interface).
You install the parent app first on your PC and the child component next on their PC.
There are apps for both Windows (10/11) & Linux (Ubuntu 26.04; other Debian-based
systems may work but aren't tested). You can work cross
platform. I.e., Linux parent - Windows child and vice versa.

## Windows Install
On your machine:
- Download the parent app you need from https://software.sumtrol.uk/blighter-restrictor/
- Install parent part simply click the Setup exe file.

On the child's machine:
- If they have an account / login on their PC check if it is has admin rights. If it does
  be aware that means they can switch the app off or remove it. If they are not clued up,
  and try it badly this "might" cause problems with the PC firewall & proxy settings. 

  READ TO THE END!!!!
- I advise downgrading them to an account without admin rights. If you don't know how, ask your friendly AI assuming
  they haven't taken over the world and enslaved us yet (Just joking Claude)! 
- This might mean you have to attend to enter the password for the endless game updates!
- **You MUST create or have your own admin account before doing this, otherwise you may lose admin control and
  recovery will be painful.**

- Signed into YOUR admin account, run the child setup exe file. It will ask some questions such as the 
  name of the account (your child's) that you want to restrict and an install account. It will
  create a local admin account for its use.
- It takes a while to install, that's normal, could take 5 mins or more depending on the machine.

## Ubuntu 26.04 install
### On the parental system
```bash
sudo apt install ./blighter-restrictor_1.4.7_all.deb
```
 then start: 
*Blighter Restrictor* from the app menu (or run `blighter-restrictor` from CLI).

### On the child's system

Do this as an administrator on the child's PC. The child's own account
should ideally **not** be an administrator. Supported: Ubuntu 26.04.
Other Debian-based systems may work but aren't tested.

```bash
sudo apt install ./blighter-child_1.4.7_all.deb     # also installs squid, openssh-server, nftables if missing
sudo blighter-setup <child-username>                # e.g. sudo blighter-setup tom
```

## Other Linux OS
It has only been tested on Ubuntu 26.04. It may work with some help
on other Debian style distributions.

## ARM
No idea! If you try it and it works let me know what you had to do. I doubt it
will run without a lot of help.

## Future
If interest, there will be a "Pro" paid version (eventually) with extended features.
That will get more formal support.

## How it works

```
 Parent PC (Linux / Windows)                Child PC (Linux / Windows)
 ┌──────────────────────────┐   SSH, pw   ┌──────────────────────────────────┐
 │ Blighter Restrictor app  │────────────▶│ blighter account                  │
 │ Filters / Activity / PC  │             │                                   │
 └──────────────────────────┘             │ Squid 127.0.0.1:3128  ── filters  │
                                          │ Firewall: child's account may     │
                                          │  only reach Squid, DNS, UDP voice │
                                          └──────────────────────────────────┘
```

* **Filtering is by domain name.** HTTPS isn't decrypted, so the log shows the
  sites visited (e.g. `www.youtube.com`) but not individual pages. The port
  doesn't matter (since 1.4.1): blocking `.example.com` blocks it on 80,
  443, 8080 or any other port, and allowing it allows it on any port.
* **Modes:** *Allow all, block some* uses the Block list. *Block all, allow
  some* uses the Allow list. Both lists are always kept.
* **No bypass by changing proxy settings.** A firewall applied only to the
  child's account rejects direct web traffic (ports 80 and 443), so every
  program's web traffic has to go through Squid and the lists. Other
  (non-web) traffic follows the mode (since 1.4.1):
  * *Allow all, block some*: every other port may go out directly - game
    servers, voice chat and so on. Games that need a blocked site to start
    still fail.
  * *Block all, allow some*: only ports 1-1023 (except 80 and 443) may go out
    directly, plus UDP 1541-1544, 19294-19344 and 50000-65535 while *Allow Discord* is on. The Store,
    Steam and most games are blocked unless they use the proxy and their
    domains are on the Allow list.
  * *Block all* (Controls tab): only DNS, and the home network as its switch
    says. *Open all*: everything.
* **>>> Filtering still works when the PC is away from home. Changes and log
  viewing only work on the home network. <<<**
* On **Windows** PCs the firewall covers the **whole PC** (every
  account, including yours), because Windows can't reliably filter outgoing
  traffic per account. See section 1b.
* **Blocked sites show a plain "This site isn't available" page** on plain
  http sites. It doesn't mention Squid, a proxy, filtering or parents, and
  Squid's own headers (`Server`, `Via`, `X-Cache`, `X-Squid-Error`) are
  removed. Secure (https) sites show the browser's own error instead (for
  example "The proxy server is refusing connections"); nothing on the PC
  can change that.
* **The home network is not filtered.** Blighter controls internet access
  only. With *Allow home network access* on (the default), the PC can
  reach printers, NAS drives and other devices on the home network's
  subnet(s) directly, and web pages on them go through Squid without being
  blocked. Setup records the private network (10.x, 172.16-31.x or 192.168.x)
  the PC is on; the Filters tab can change it, including to other ranges
  (with a warning, because websites in a non-private range would bypass the
  filter).
* **Discord** has its own per-child switch, *Allow Discord* (Filters tab). It
  covers Discord's web addresses (including its voice servers,
  `*.discord.media`, on any port) and, for voice and video calls, outgoing
  UDP 1541-1544, 19294-19344 and 50000-65535. It wins over both lists. Note: while Discord is allowed,
  those UDP ranges are open to **any** program, so a child who is an
  administrator could run a VPN on a port in those ranges. For tight control,
  make the child a standard user, or switch Discord off.
* **Opera downloads are blocked** by default (*Block Opera downloads*, Filters
  tab). Opera has a free built-in VPN that can't be switched off, so Squid
  refuses opera.com and Opera's download servers. An Opera that's already
  installed isn't removed. Switch it off per child if you want Opera.
* **VPNs that need a paid subscription** (for example Brave's) are not
  specially blocked. Blighter assumes a parent who pays for one and has chosen
  to let the child use it doesn't want it blocked. But frankly in this case
  the app's value is questionable. But it's free ...


## 1. Install the parent app (first)

**Ubuntu:** `sudo apt install ./blighter-restrictor_1.4.8_all.deb`, then start
*Blighter Restrictor* from the app menu (or run `blighter-restrictor`).

**Windows:** run `BlighterRestrictor-Setup-1.4.8.exe` (see "Building for
Windows" below). The installers are signed by Ian Packer. While the
certificate is new, Windows SmartScreen may still show a warning for early
downloads: check it names Ian Packer as the publisher, then click
*More info → Run anyway*.

On first start it shows a short *Getting started* note (also under *Help*).

## 2a. Set up a child's Linux PC

Do this as an administrator on the child's PC. The child's own account
should ideally **not** be an administrator. Supported: Ubuntu 26.04.
Other Debian-based systems may work but aren't tested.

```bash
sudo apt install ./blighter-child_1.4.8_all.deb     # also installs squid, openssh-server, nftables if missing
sudo blighter-setup <child-username>                # e.g. sudo blighter-setup tom
```

The first time, setup asks you to confirm that the parent app is already
installed on your own PC. It then asks you to choose a password for the
**blighter** admin account (you enter it in the parent app). It then:
* saves the existing `/etc/squid/squid.conf` as `squid.conf.pre-blighter-<date>` and installs its own
* allows SSH password login for the `blighter` account only, and switches SSH on
* starts the child-only firewall (`blighter-firewall.service`, started at every boot)
* switches on the login times check (`blighter-login.timer`, every minute; since 1.4.0)
* sets the desktop proxy to 127.0.0.1:3128 and locks it
* makes the Discord launcher (.deb or snap) use the proxy, if Discord is installed

At the end it shows the **address to enter in the parent app** (the PC's
home-network address), with the child's username and the admin login. Keep the
PC switched on and on the home network until the parent app has connected. The
child must log out and back in once.

Later, as a parent on the child's PC:
* `sudo blighter-setup --details` shows the current address again and checks
  and repairs the connection (SSH, the sudo rule, the firewall, Squid). The
  PC's SSH host keys are kept; only missing ones are created.
* `sudo blighter-setup --password` changes the `blighter` password (then enter
  the new one in the parent app with *Edit*).

Notes:
* Discord is allowed by default; switch it off or on in the parent app (Filters
  tab, *Allow Discord*).
  Running setup again keeps the earlier choice.
* Upgrading from an earlier version rewrites the Squid rules with the new settings
  (neutral error page, Discord switch) and keeps the lists. 
* If Squid on the PC already looks set up by something else, setup stops
  before changing anything and asks whether to replace Squid's settings (add
  `--replace-squid` to skip the question).  The old `squid.conf` is saved and put
  back on removal.
* To undo everything: `sudo blighter-setup --remove` (or `sudo apt remove blighter-child`).
  Since 1.4.7, if Squid was installed for Blighter, `--remove` offers to remove
  Squid and its activity log too (default yes; Blighter's package goes with it).
  `apt remove blighter-child` deletes the activity log and shows the command to
  remove Squid. A Squid that was there before Blighter is never removed; only
  its activity log is offered for deletion. If `squid.conf` was changed after
  Blighter wrote it, the changed file is kept as
  `squid.conf.blighter-removed-<date>` before the earlier one is put back.

## 2b. Set up a child's Windows 10/11 PC

Use 64-bit Windows 10 or 11 (Home or Pro). Sign in to a **parent
administrator account** on the child's PC, not the child's account.

1. Install the parent app on your own PC first (section 1). The installer's
   first page asks you to confirm this.
2. Copy `BlighterChild-Setup-1.4.8.exe` to the child's PC.
3. Double-click the setup exe and follow the directions.
4. It may take a while on some steps, do not give up unless sure it's failed.
5. Pick the child's account from the list, then
   choose a password (10+ characters) for the hidden **blighter**
   administrator account. You enter this password in the parent app.

While it runs, each step shows how long it usually takes and, afterwards, how
long it took. Slow steps print an indicator line every 30 seconds, and
the PC is kept awake. If setup stops part-way, through an error, it offers
to undo what it has done so far (the default is yes). If the PC is switched
off part-way, running setup again offers to finish or undo, and the parent
app's PC tab warns that setup didn't finish. To update a PC from an earlier
version, run the new setup over the top. Its saved "before" state is kept.

Setup then:
* **before changing anything else**, creates a Windows restore point called
  *Before Blighter Restrictor*. It switches on System Protection for C: if it's
  off. It also saves the PC's current settings in
  `C:\ProgramData\BlighterChild\state\pre-install.json`: firewall defaults,
  browser proxy policies, the child's own proxy setting, and whether OpenSSH,
  Squid and the `blighter` account already existed.
* downloads and installs **Squid for Windows** (Diladele, Squid 7.8) if it's
  missing, and locks `C:\Squid` so only administrators can change it.
  Folders made at the root of C: are otherwise changeable by every signed-in
  user, which would let a child edit the filter.
* copies the helper, with its own private copy of Python, to
  `C:\ProgramData\BlighterChild` (locked the same way)
* creates the hidden `blighter` administrator account and switches on
  Windows' own **OpenSSH Server**
* saves the existing `squid.conf` as `squid.conf.pre-blighter-<date>` and
  installs its own. Squid for Windows can't read Windows' DNS settings, so
  it uses 1.1.1.1 and 8.8.8.8. To use others, run
  `blighter-setup.ps1 -DnsServers "9.9.9.9 149.112.112.112"`.
* sets up the **whole-PC firewall**. Outgoing traffic is blocked by
  default. Only Squid, Windows' own services (DNS, DHCP, time, Windows
  Update, Defender, network check, Microsoft account sign-in, Edge updates),
  ping, UDP 1541-1544, 19294-19344 and 50000-65535 (Discord voice), the home network (printers,
  NAS...) and, under Filtered, the mode's direct ports (see *No bypass by
  changing proxy settings* above) can go out. All other "allow
  outgoing" rules (Store apps, Xbox, games) are switched off, and their names
  are recorded so removal can switch them back on. Under the Controls tab's
  *Open all* (since 1.4.1) outgoing traffic is allowed by default instead,
  so everything can go out; Filtered and Block all block it again.
* allows incoming SSH only from the local network or the recorded home
  network (even with home network access off), and only while Windows
  calls the network **Private**. If the home Wi-Fi is set to *Public*, setup
  offers to change it.
* points the child's proxy setting, and the Edge, Chrome, Brave, Vivaldi and
  Firefox proxy
  policies, at Squid (127.0.0.1:3128), and greys out Windows' proxy page
* adds a scheduled task, **Blighter Restrictor\Enforce**. As SYSTEM, at start-up,
  at every log-on and every 10 minutes, it repairs the firewall and proxy
  settings and restarts Squid or SSH if they've stopped. A second task starts
  a new Squid log each night (14 old logs are kept).

**Warning - children who are administrators.** On many family PCs the child's
account is an administrator, often because it was the first or only account.
Setup and the parent app both warn about this. An administrator can switch
off the firewall, stop Squid, delete the task or uninstall everything. The
filter still works, and the parent app shows what's in force, but nothing on
the PC can stop an administrator who goes looking. To fix it, create (or
keep) a separate parent administrator account, sign in to it, then in
*Settings → Accounts → Other users* change the child's account to *Standard
user*.

Notes for Windows:
* If the parent app can't connect (it times out) although the PC is on
  and on the home Wi-Fi, turn the PC's Wi-Fi off and on, then try again.
  Windows occasionally works out its "local network" wrongly after a cold
  start; since 1.2.4 SSH is also allowed from the recorded home network, so
  this should be rare.
* Discord (desktop app) uses Windows' proxy setting for text. Voice and video
  use the UDP exception. Both follow the *Allow Discord* switch in the
  parent app's Filters tab (setup asks for the starting value; `-NoVoice`
  blocks it without asking).
* Store apps (Microsoft Store, Xbox, Minecraft from the Store, Mail) are
  usually **offline**. Windows doesn't let them use a proxy on the same
  PC, and their firewall rules are switched off. That also stops the child
  installing Store apps.
* Office, Chrome and other programs that update themselves through their own
  background service can't update while the filter is on. Windows Update,
  Defender and Edge updates still work.
* Browsers show "managed by your organisation". That's the proxy policy.
* The Finished page shows the **address to enter in the parent app**, the
  child's username and the admin login. Setup adds **no Start menu or desktop
  shortcuts**, so nothing catches the child's eye (the Start menu entries of
  1.2.5 are removed on update). The parent's tools are in
  `C:\ProgramData\BlighterChild`.
* **Blighter-Details.cmd** - to open it press *Windows key + R* and type
  `C:\ProgramData\BlighterChild\Blighter-Details.cmd`. It shows the
  current address for the parent app, can check and repair the connection
  (OpenSSH, Squid, the SSH firewall rule, the network type) and change the
  `blighter` password. The PC's SSH identity (host keys) is never replaced.
* **Blighter Open All.cmd** (in `C:\ProgramData\BlighterChild`, asks for
  administrator rights) is the Controls tab's *Open all*, set at the PC:
  everything is allowed out of the PC, **browsing is still recorded**, and
  the parent app shows "set on the PC itself". **Blighter Filtered.cmd** puts
  the filters back. (They replace 1.2.x's *Pause* / *Resume Blighter
  Child.cmd*; Pause switched Blighter off and stopped recording.)
* For troubleshooting only, an administrator can still switch Blighter
  **completely** off without uninstalling, from an administrator PowerShell:
  `powershell -ExecutionPolicy Bypass -File C:\ProgramData\BlighterChild\blighter-system.ps1 off`.
  The firewall, browser policies and the child's proxy go back to how they
  were before setup, so **no activity is recorded**. The parent app can still
  connect and shows a red notice; choosing any setting on its Controls tab
  (or *Blighter Filtered.cmd*, or `... blighter-system.ps1 on`) switches it
  back on. There is deliberately no double-click file for this.
* **Remove Blighter Child.cmd** (from the zip or from
  `C:\ProgramData\BlighterChild`) puts the PC back as it was before setup.
  Run over SSH (since 1.4.1) it warns that the connection will close
  part-way - it removes the SSH server - and then runs the removal on the PC
  by itself, answering every question with its default (yes), so it finishes
  anyway; the full output is in `C:\Windows\Temp\Blighter-Remove.log`.
  What it does:
  * firewall defaults, the switched-off rules, browser policies and the child's
    proxy setting are restored from the saved record
  * networks that setup marked Private go back to Public
  * anything setup added is removed: it deletes the `blighter` account and its
    profile, stops, disables and uninstalls OpenSSH Server, uninstalls Squid,
    and deletes `C:\ProgramData\BlighterChild`. It asks before each; the
    default answer is yes. Anything that was there before setup is left as it
    was. When Squid stays (it was there before setup, or you kept it), it
    asks whether to delete Squid's activity log (since 1.4.7; default yes), and
    a `squid.conf` changed after Blighter wrote it is kept as
    `squid.conf.blighter-removed-<date>` before the earlier one is put back.
  * If anything still behaves differently, use System Restore and pick
    *Before Blighter Restrictor*.
* Emergency fix if the scripts are missing. In an administrator PowerShell, run
  `Get-ScheduledTask -TaskPath "\Blighter Restrictor\" | Unregister-ScheduledTask -Confirm:$false`
  then `Set-NetFirewallProfile -All -DefaultOutboundAction NotConfigured`.
  This restores internet straight away.

## 3. Using the app

* **Add** a child: name, the PC address shown at the end of the child setup,
  the child's username (as given to the setup), admin login `blighter` and its
  password. The app remembers the PC's SSH identity the first time it
  connects. Each PC can be listed only once; a PC already listed twice is
  pointed out when the app starts, so you can remove the extra entry.
  *Test connection*
  checks it, says whether the PC is Ubuntu or Windows (it's recognised
  automatically), and warns if the child is an administrator. Passwords are kept in the system keyring (GNOME Keyring /
  Windows Credential Manager).
* **Filters tab** (called *Rules* before 1.2.9): pick the mode and edit the lists, one domain per line:
  * `.example.com` – the site **and all subdomains** (normal choice)
  * `example.com` – that exact name only
  * `# text` – a comment
  * `*.example.com` and pasted web addresses are converted automatically.
    Duplicates, and entries already covered by a `.domain` entry, are removed.
  * **Allow Discord** (top row, with *Block Opera downloads* and *Home
    network access*; the mode is on the row below) switches Discord on or off for that
    child, whatever the lists say. Discord lines typed into a list are
    pointed out, because they have no effect. PCs with a child version
    older than 1.2.2 show the switch greyed out.
  * **Block Opera downloads** (on by default) stops
    Opera being downloaded. PCs older than 1.2.4 show it greyed out.
  * **Apply to PC** sends the lists and the switches. The PC
    checks them with Squid and reloads it. If Squid rejects them, the
    previous rules are restored automatically.
  * **When a PC can't be reached**, the tab shows the last filters read from
    or applied to it, in blue italics with a note saying when they were
    saved, as they may not be current. They can't be changed until the PC
    answers again (*Reload from PC*).
* **Finding PCs again:** if a child's PC is not at its last address (the
  router gave it a new one), the app searches the home network for it - the
  /24 network of its last address and of your own PC, SSH port only - and
  checks each answer against the saved SSH identity before sending any
  password. The new address is saved and the list updated. This happens by
  itself when connecting, and for PCs shown offline (at most once a minute
  each).
* **Reconnect** (under the children list): *Find automatically* searches now;
  or enter the address shown on the child's PC (*Blighter-Details.cmd* on
  Windows, `sudo blighter-setup --details` on Ubuntu) and, if it changed, the
  new password. If the computer at that address has a different identity -
  after reinstalling Blighter on it, or with a new PC - the app says so and
  only remembers the new identity when you confirm it is the right PC. The
  child's name, username and the PC's rules and activity log are not changed.
* **Activity tab:** the PC's Squid log, newest first, with filters (time,
  site, blocked only) and a *Summary by site* view. Activity is **collected
  automatically in the background** (every 10 seconds) for every child the app
  is logged in to - whichever child or tab is shown, and also under Block all
  and Open all - until you log out of that child or close the app. Only new log
  lines are fetched each time. *First fetch: last N lines* (100 by default)
  sets how much history is fetched when collection starts; *Load history*
  (with *Include older logs* if wanted) fetches more and adds it without
  duplicates. The tab says when the activity was last updated, or that it is
  out of date if the PC can't be reached (it keeps retrying). **Right-click** a row to add that site, or its
  parent domain, to the Block or Allow list. Then press *Apply to PC* in
  the Filters tab.
  Tip for *Block all, allow some*: sites often need extra domains for images
  and scripts (e.g. `.gstatic.com`, `.cloudfront.net`). Tick *Blocked only*
  to find and allow them.
* **Home network access** (Filters tab, beside the Discord and Opera switches) switches the
  home network on or off for that PC and shows its subnet(s), e.g.
  `192.168.1.0/24 (Home Wi-Fi)`. *Use current network* asks the PC
  which network it's on now. Applied with *Apply to PC*.
* **PC tab:** what is actually in force on the PC, read back from it:
  health checks (system, filtered user, whether the child is an
  administrator, Squid running, firewall active, proxy locked), the generated
  rules, both lists, `squid.conf` and the firewall rules.
  The settings appear straight away; the health checks follow (a few
  seconds; on Windows up to a minute). *Reload Squid* rewrites the generated
  rules and re-reads the configuration on demand.
  *Mode in force* also shows Block all or Open all when one is on.
* **Controls tab** (since 1.3.0, replacing *Pause* / *Resume filtering*):
  * **Filtered / Block all / Open all** - takes effect as soon as you click.
    *Filtered* uses the Filters tab. *Block all* blocks every website and
    Discord (including Discord voice); the home network stays as its own
    switch says, and the parent app can always reach the PC. *Open all*
    allows **everything** out of the PC (since 1.4.1): websites on any port,
    games, the Microsoft Store, Discord and any other program - the only
    difference from no Blighter at all is that **browsing is still
    recorded**, because the browsers keep using Squid. (Before 1.4.1 it only
    opened websites; games and the Store stayed blocked by the firewall.)
    The filters are kept whatever you choose. Under Filtered and Block all
    the firewall makes Squid the only way out, so all web activity is
    recorded. It lasts
    across restarts. The children list shows "- BLOCK ALL" or "- OPEN ALL"
    in red, and the Filters tab says its filters are not in force. If it was
    set at the PC (see *Blighter Open All.cmd* below, or
    `sudo blighter-apply open local` on Ubuntu) the tab says so.
  * **Login times** (since 1.4.0) - up to two allowed periods for each day.
    Outside them the child's account is locked (no new logins); a child who
    is logged in gets warnings (at 15, 5 and 1 minutes, at 5 and 1, or
    none) and is then logged out, or the PC shuts down. Times are typed as
    HH:MM, any minute (since 1.4.3): `9:05` becomes 09:05, 00:00 is the
    start of a day and 24:00 its end, and a bad time is marked red and
    can't be applied. Login times follow the child PC's own clock, so the
    tab warns (and marks the child in the list) if its local time differs
    from the parent PC's by more than 2 minutes, if its time zone differs,
    or if its automatic time setting is off (since 1.4.6). **Extra time** allows logging in
    until a chosen time today and ends by itself. The PC enforces it on its
    own, so it works with the parent app closed. Only the child's account
    is locked, and the PC refuses login times if that account is an
    administrator. Ubuntu shows "Your account has expired" at a locked
    login; Windows shows that the account has time restrictions.
  * **Keep child system clock aligned with mine** (PC clock, since 1.4.6) -
    the child PC takes the parent PC's time zone and switches its automatic
    time setting on; at every start and every hour it checks them again
    (putting back anything changed on it) and syncs with the internet time
    server, with the parent app closed too. While the parent app is
    running it also sets the child's clock to its own when it is more than
    2 minutes out. Unticking puts the child PC's own automatic or manual
    setting back; the corrected time and time zone stay. Whether ticked or
    not, a child PC with automatic time on is asked to sync at start and
    hourly.
  * **Log child out**, **Restart PC**, **Shut down PC** - each asks first,
    then happens straight away, or after warnings on the child's screen at
    5 and 1 minutes, or at 15, 5 and 1 minutes. A waiting one can be
    cancelled. Since 1.4.3 the wait counts elapsed time on the PC, so
    correcting its clock doesn't make it early or late, and it is dropped
    if the PC restarts (or loses power) or the child signs out first. A
    shutdown or restart set while the child isn't signed in still happens.
    Logging out does not stop the child logging back in unless login times
    lock the account.
  * Every child PC needs Blighter child 1.4.0 for this tab.
* While the app waits for a PC, the status bar shows **Working…** with a
  moving bar, and that tab's buttons are greyed out. Windows PCs take a
  few seconds per request; Ubuntu PCs answer almost at once.

* **Logging out:** a child shown in **bold** has an open SSH session to their
  PC. Selecting a child logs in to their PC and starts collecting their
  activity. *Log out* closes it for the selected child (and stops collecting
  their activity), and *File → Log out of all PCs* (Ctrl+L) closes them all.
  Sessions also close whenever the app is closed. There is no automatic
  log-out after idle minutes, as that would stop the activity collection.
* **Closing the app** (since 1.4.2) is immediate: reads still in progress
  (activity, PC tab) are simply dropped. Only if a change is still on its way
  to a PC (*Apply to PC*, a Controls action, login times) does the app wait
  for it, showing *Shutting down ...* until it has arrived.
* **Text size:** *View → Larger text / Smaller text / Normal text size*
  (Ctrl +, Ctrl −, Ctrl 0), from 80% to 300%. The size is remembered.

Settings are stored in `~/.config/blighter-restrictor/` (Linux) or
`%APPDATA%\BlighterRestrictor\` (Windows). Each PC keeps its own list of
children and passwords, so on a second parent PC add the children again.

## Limits

* A determined child with physical access could get round this using recovery
  mode or a USB boot. Setting a GRUB password and a BIOS/UEFI password closes
  that gap if it's needed later.
* For blocked HTTPS sites the browser shows its own proxy error, not the
  "This site isn't available" page, and that error mentions a proxy. Windows'
  proxy settings also say "managed by your organisation". A curious child
  can therefore still find out that a filter is in place.
* DNS (port 53) stays open for the child's account. That's harmless for web
  filtering, which is done on site names by Squid.
* Windows: a child who is an administrator can undo everything (see 2b).
  Booting from USB or reinstalling Windows gets round it too. A BIOS/UEFI
  password and BitLocker close that gap if needed.
* Windows: the Windows component is checked automatically on GitHub's Windows Server
  machines & my own family's. It won't catch every problem as everyone's environment
  is a little different.

## Privacy

Blighter Restrictor sends nothing to the developer or anyone else; everything
stays on your own PCs. See [PRIVACY.md](PRIVACY.md) (also at
<https://software.sumtrol.uk/blighter-restrictor/privacy/> and in the app under
Help → Privacy policy).

## Licence

Copyright (C) 2026 Ian Packer.

Blighter Restrictor is free software, licensed under the **GNU General Public
License v3.0 or later** (`GPL-3.0-or-later`); the full text is in [LICENSE](LICENSE).
You may use, copy, modify and redistribute it. If you distribute it, or a
modified version, whether free or for a fee, you must do so under the same
licence and make the complete source code available to the people you give it
to. It comes with **no warranty**.

Libraries used: PySide6 / Qt (LGPL-3.0), Paramiko (LGPL-2.1-or-later),
keyring (MIT). The Windows build also bundles their dependencies (e.g.
cryptography, bcrypt, PyNaCl), each under its own licence. Ubuntu child PCs
use Squid (GPL-2.0-or-later) and nftables from Ubuntu. Windows child PCs use
Squid for Windows from Diladele B.V. (GPL, downloaded during setup) and the
Windows child package bundles the python.org embeddable Python (PSF License).

## Files

| Path | Purpose |
|---|---|
| `common/domains.py` | Domain validation and the Discord switch rules, shared by the app and the PC helpers |
| `common/blockpage.py` | The neutral error page and Squid header settings, shared by both PC helpers |
| `common/logtail.py` | Reads the activity log a piece at a time (only new lines), shared by both PC helpers |
| `common/lockout.py` | Login times, warnings and warned actions (since 1.4.0), shared by the app and both PC helpers |
| `tests/` | Login times tests (`python3 -m unittest discover -s tests -p "test_lockout.py"`) and the Find PCs test |
| `parent/blighter_parent/` | The GUI app (Qt / PySide6, Paramiko SSH, keyring) |
| `parent/packaging/` | Ubuntu launcher, menu entry and package control file |
| `child/files/usr/sbin/blighter-setup` | One-time PC setup / removal |
| `child/files/usr/sbin/blighter-apply` | The only root command the app may run |
| `child/files/usr/sbin/blighter-firewall` | Child-only nftables firewall |
| `child/files/usr/share/blighter-child/squid.conf` | Managed Squid configuration |
| `child-windows/blighter-setup.ps1` | Windows PC setup / removal |
| `child-windows/blighter-system.ps1` | Windows whole-PC firewall, proxy policies, self-repair task |
| `child-windows/blighter-warning.py` | Windows: the warning box shown in the child's session, with no console window (since 1.4.2; replaces 1.4.0's blighter-warning.ps1) |
| `child-windows/blighter-apply.py` / `.cmd` | Windows helper the app runs over SSH (same commands as Ubuntu's) |
| `child-windows/squid.conf` | Managed Squid configuration for Squid for Windows |
| `child-windows/blighter-details.ps1` | Windows: connection details, repair and password change for a parent |
| `child-windows/*.cmd` | Double-click install / Open All / Filtered / remove / details (Blighter-Details.cmd) |
| `build-windows-child.sh` | Builds the Windows child zip |
| `windows/` | Windows build script, installer definition, icon (parent app) |
| `LICENSE` | GNU General Public License v3.0 |
