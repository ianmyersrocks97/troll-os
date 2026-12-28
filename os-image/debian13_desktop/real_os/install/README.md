# Putting Troll OS on an external USB SSD

**Do not run the write step until Ian has approved the exact drive by name, size and serial number.**

You need an external USB SSD of 128 GB or more (1 or 2 TB is ideal), the image file, and its SHA-256, which `build.py build` prints.
Installing erases the whole SSD. If Windows uses BitLocker, save your recovery key first.

1. Unplug other USB drives. Plug in the new SSD.
2. Open PowerShell in this folder and look. This changes nothing:
   `powershell -ExecutionPolicy Bypass -File Install-TrollOS.ps1 -Image <image file>`
3. Find the SSD by name, size and serial number. A new SSD is normally **REFUSED** because it comes with one volume. Follow the steps
   printed under it (copy off what you want, then delete that volume in Disk Management), and look again until it says **ALLOWED**.
4. Right-click Start, choose **Terminal (Admin)**, go to this folder and type the serial number yourself:
   `powershell -ExecutionPolicy Bypass -File Install-TrollOS.ps1 write -Image <image file> -Sha256 <hash> -Serial <serial number>`
   Keep the PC awake. The image is checked, written, and read back. If it stops, the SSD is left empty: run the same line again.
5. If Windows offers to format the SSD, choose **Cancel**. Shut the PC down.
6. Turn it on, open the PC's one-time startup menu (often F12, F11 or F8), and choose the USB SSD. Do not change the startup order.
7. Choose whether to lock your files. Write the passphrase down. Then make your own account and password.
8. The first start copies the system to the second slot in the background. Leave the PC on until the drive goes quiet.

## Good to know

* **Forgotten passphrase:** the files on the SSD are gone for good and nobody can reset it. Troll OS can be installed again with empty files.
  A wrong try changes nothing, and there is no limit on tries.
* **What the lock covers:** files, accounts, saved Wi-Fi and AI memory. Not the system itself. It protects a lost or stolen drive.
  It does not protect against someone who changes the drive and hands it back.
* **Power cut during the first start:** before the storage is ready, it asks the questions again. After that, it carries on.
* **Two Troll OS drives in one PC** (a USB stick and an SSD, for example) are fine when both were written by this installer: each gets
  numbers of its own, and Troll OS uses only the drive it was started from. A drive cloned with another tool has the same numbers as
  the first one. Troll OS then stops at start and asks you to unplug one.
* **System updates are off.** There is no approved release key yet, so Troll OS accepts no update package. Install a new image instead.
* **If a copy of the system does not start,** the PC restarts into the other one. If the desktop works and you are logged in, it waits until you restart.
