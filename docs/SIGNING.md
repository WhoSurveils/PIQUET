# Signed updates

Piquet's updates are signed. Every copy checks the newest commit against the keys in `deploy/trusted-signers` before it installs it, and holds anything else (Settings > Updates says why). The list is read from the version already running, so an update can't add its own signer.

Running your own fork? Put your own key in instead, or empty the file to skip the check:

```
ssh-keygen -t ed25519 -C "piquet signing" -f ~/.ssh/piquet_signing
git config gpg.format ssh
git config user.signingkey ~/.ssh/piquet_signing.pub
git config commit.gpgsign true
```

then add a line `yourname ssh-ed25519 AAAA... piquet signing` (your `.pub` file) to `deploy/trusted-signers` and commit it. A copy that still trusts the old list won't take that commit, so turn signature checks off in Settings > Updates for that one update, or clone fresh. To show "Verified" on GitHub, add the same `.pub` under Settings > SSH and GPG keys as a Signing key.

Signature checks can be turned off in Settings > Updates.
