# English number-pad vocabulary

The English index uses Grady Ward’s [Moby Word Lists](https://www.gutenberg.org/ebooks/3201), placed in the public domain by the author. The [source page](https://www.gutenberg.org/files/3201/3201-h/3201-h.htm) links to the common dictionary and the two frequency lists. The Fedora RPM records this component as `LicenseRef-Fedora-Public-Domain`.

The generator keeps lowercase ASCII entries of 3–20 letters, adds common conversational words and prefixes, and orders alternatives for the same number sequence. It keeps no server data, account information or user history.

To reproduce the index, place `common.txt`, `freq.txt` and `freq-int.txt` from that page together in a directory. From a source checkout run `python3 tools/build_keypad.py DIRECTORY`. The generator verifies each input against the SHA-256 digest in the script. Building the RPM and typing both use the checked-in index offline.
