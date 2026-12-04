# ToDo

## Next Increment

### Bugs in 1.4.2

- The warnings on lockout are unreliable. A child reported being logged in and receiving no warnings before lockout. In testing I found the opposite. The 15 + 5 minute warning occurred at the correct times before lockout but then happened again. So I received 2 sets of warnings and lockout occurred after 30 mins not 15 mins. There should be 1 warning 15 mins before and a follow up 5 mins before & then locked. If warning have been chosen, it is acceptable to wait for the warning times but not more. E.g,, if lockout set at 19:50 for a lockout at 20:00 and both warnings set, the first 15 min warning should occur immediately, the 5 min occur 10 mins later and actual lockout at 20:05. Next time in the cycle warnings and lockout would occur as expected with lockout at 20:00 after a warning at 19:45 & 19:55. Believed a time sync issue on child's PC.

### Minor Improvements

- Control used to set lockout times is nasty. It stretches over full vertical viewport height and is difficult to scroll beyond as arrows may be in hidden part of screen. Suggest allowing numerical setting via keyboard to any time hh:mm or with only 30 min granularity graphically.

### Commercial / Marketing

- Microsoft certificate - get one, does it cover updates, how?
- Microsoft Store
- Repos for Debian
- General publicising
- Build user document

## Future Releases

### Major Upgrades

- Consider pushing updates from parent app, i.e., once there is a running ssh server on the child.
- Offline setting of lockout schedules. Picked up when child comes online.
- Offline setting of filters.
- Install and setup VNC as view only by default, link to it from this app.
- See inside encryption to ne able to block query strings. E.g., Google AI. SSL Bump.

