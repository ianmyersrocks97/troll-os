# Ask Trollie about a code project

Open **Ask Trollie** with **Super + Space**. Choose **Add files** and note the Downloads/HIVE folder shown for your profile. Put a small project folder there, reopen Add files, select **Code folder** and choose **Use folder**. A source ZIP is also accepted. Check the draft, choose **Review plan** and approve with a click or key. Source stays on this machine. Only attach code you want analyzed.

Use Dictate or type the questions below. Check the spelling of function names before approving. Spoken words separated by spaces can match underscores or mixed capitalization. You can change the draft before review. Voice cannot approve.

| Try this | What to check |
|---|---|
| Hey Trollie, map this codebase real quick | Check the selection and skip count before approval. Open Results for the full code-map.txt. |
| Where is checkout defined? | Find the file and source line. |
| What calls charge? | Look for checkout as a direct caller. |
| What functions does checkout call? | Look for charge. |
| What breaks if I change charge? | Inspect potential callers up to six levels away. Dynamic calls may be missing. |
| What changed in my code? | Attach the updated project first. Check the added, changed and absent files before using the new snapshot. |
| Forget my code map | After approval ask “What calls charge?” again. Trollie should ask for a project. Old result files remain in job history. |

To try those names, save this as `shop.py` in a new folder with a blank `__init__.py` and a README. The latter two should be skipped. After mapping, change the first return value and attach the same folder again to compare.

```python
def charge():
    return 20

def checkout():
    return charge()

def buy():
    return checkout()
```

## What is saved

Each profile has one current snapshot. A new scan replaces it after successful approval and completion. The map contains names, file paths, line numbers, hashes and links. Source copies and the engine database are temporary. A saved answer can grow stale. Reattach the folder to refresh it. The scanner skips many generated, hidden and sensitive files and folders. Filtering cannot identify every secret.

The limits are 1,000 selected UTF-8 source files, 512 KiB per file and 8 MiB total. Use a smaller subfolder for larger projects. ZIPs with unsafe paths, links, encryption or duplicate entries are refused. A skipped folder counts as one skipped entry in the picker.

## Checks for a test profile

Cancel a scan with STOP and confirm that the old map is intact. Switch profiles and verify that another profile cannot query the map. Restart the coordinator or reboot, then ask again in the original profile. Check that “Find my iPhone” and “Find a cooking class” produce no code plan. Verify that the original Home Room and Results still open, and that you can still ask “What is six times four?”

