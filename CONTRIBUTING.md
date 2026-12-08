# Contributing

PortWarden is a hobby project. Issues and PRs are welcome, but replies may take a while, and I may say no to features that make it bigger than it needs to be.

To test locally, run the plugin directly: `./plugin/portwarden.10s.py`. The first line should start with `⚡` and nothing should print `⚠️`. To try it in the menu bar, run `bash scripts/install.sh --no-launch` and refresh SwiftBar. Before opening a PR, run `python3 -m py_compile plugin/portwarden.10s.py`, `shellcheck scripts/*.sh` and `python3 tests/e2e.py` (about 15 seconds; it starts a few local test servers in a throwaway home folder and cleans up after itself).

Keep it one file, standard library only, no network calls, and never weaken the safety checks (own processes only, protected list, confirm before every kill).
