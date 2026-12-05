# Artifacts index

## Context
claude.ai keeps an artifact in the account that published it, and has no API to share one or to read
whether it is shared. When Claude Desktop moves to another account, the owner shares the old account's
artifacts with the other accounts by hand. They need one up-to-date list, on the Mac and on the SSH hosts.

## Plan
- `watch` reads `publishedArtifacts` from every Code-tab card (archived ones too; cards of deleted
  sessions are left out), gives each artifact the account Claude Desktop was signed in to at its
  `updatedAt` (watch's history, as `foreign_artifacts` does), and rebuilds `artifacts.json` in
  claude-relay's folder each pass: new artifacts appear, ones gone from their cards disappear, and their
  shared marks go with them.
- Each pass writes `artifacts.html` atomically: one tab per owning account, link, title, date,
  shared/pending, the other accounts' emails with copy buttons, an "open all pending" button and the
  `claude-relay artifacts shared <link>` command next to each pending item.
- `claude-relay artifacts` prints the page's path and the pending artifacts;
  `artifacts shared <link>|--all <account>` marks them shared; `artifacts email <account> <address>`
  sets the email shown for an account.
- `_sync` carries the list, marks and emails to each host, which writes the same files; the host's marks
  come back in the reply and are merged on the Mac (union).

## Left out
- Unmarking an artifact: not asked; editing artifacts.json works.
- Reading sharing state from claude.ai: no API.

## Done
Tests in `tests/test_artifacts.py` green with the rest of the suite; README, CHANGELOG, version 2.5.0.
