# Switching updates on

Today no release key exists. Every product image has updates OFF and says so in Trollie, under Safety. These steps are only
for the day Ian decides to start releasing. Until then nothing here has to be done.

## 1. Make the key (once, about 15 minutes)

You need a PC that is **not on any network**, two new USB sticks and paper.

1. Copy `make_release.py` to the PC. Pull the network cable and switch Wi-Fi off. The tool checks this and refuses otherwise.
2. Run `python3 make_release.py keys /path/on/the/stick/release-keys`.
3. Choose two different passphrases, one for the root key and one for the signing key. Write both on paper.
4. Copy the folder to the second stick. Keep the sticks in two different places, and the paper in a third.
5. Copy only `root.cert.pem` back to the building PC. It is public. The files that end in `.key.pem` never go on a PC that
   has internet, into this repository, or into a cloud drive.

If the root key or its passphrase is lost, PCs that trust it can no longer get updates. They then have to be installed again.

## 2. Build an image that trusts it

1. Put `root.cert.pem` into `overlay/etc/rauc/keyring.pem`.
2. In `overlay/etc/rauc/system.conf` add:

   ```
   [keyring]
   path=keyring.pem
   check-purpose=codesign
   ```
3. `builder.sh` refuses such an image on purpose (`no_update_key`). Change that check so that it expects exactly this
   certificate, by its SHA-256. That is the moment the decision is recorded in Git.
4. PCs that already run an older image do not know the key. They need this image from the installer once.

## 3. Make an update

1. Build and prove the new product image as usual, without `--owner`. A private image (`troll-os-private.raw`) is refused, also after renaming it.
   Never copy or upload that file: it is for its owner's own PC, and only the installer takes it.
   Its version is the time of the build, so a newer build is a newer version.
2. On the PC with the signing key: `python3 make_release.py bundle troll-os.raw release-keys troll-os-VERSION.raucb`.
3. Test the file on a spare PC first. Save it in Downloads or plug in the drive it is on. In Trollie: Safety, Look for a new version, Install, type your password.

What happens on a PC: the signature is checked, an older version is refused, the file goes into the other system copy, and
the next start uses it. If there is no picture or the AI core does not answer, the PC goes back by itself.

An update does not change the start menu itself or the small start-up programs before it. Those come from the installer.

The signing key is valid for three years. A new one is made with the root key (`signer()` in the tool); PCs need nothing new.
