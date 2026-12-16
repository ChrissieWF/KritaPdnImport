# Krita Paint.NET (.pdn) Import

A Krita plugin that imports layered Paint.NET files (PDN3 format, Paint.NET 3.x–5.x). Layer names, visibility, opacity and blend modes are preserved. Pure Python, no dependencies.

## Install

1. Download `pdn_import.zip` (or build it, see below).
2. In Krita: **Tools → Scripts → Import Python Plugin from File…** and select the zip.
3. Restart Krita.

Manual install: copy `pdn_import.desktop` and the `pdn_import` folder into Krita's `pykrita` resource folder (Settings → Manage Resources → Open Resource Folder).

## Use

**Tools → Scripts → Import Paint.NET (.pdn)…** (multiple files allowed). Krita plugins cannot register new file types, so `.pdn` does not appear in File → Open.

## Limitations

- Result is an 8-bit RGBA sRGB document.
- Only the PDN3 layout is supported (all Paint.NET releases to date).
- Paint.NET's Reflect and Glow modes differ slightly from Krita's modes of the same name.
- Tested on a limited set of files; please open an issue with a sample if one fails.
- Tested on Krita 5.3.5

## Troubleshooting

- **Menu entry missing after restart:** enable *Paint.NET (.pdn) Import* under **Settings → Configure Krita → Python Plugin Manager** and restart again. Some Krita versions may not enable imported plugins automatically.
- **"No modules found" when importing the zip:** use the zip from `build_zip.py` or the release, not one made with another tool (Krita needs an explicit `pdn_import/` folder entry). Otherwise use the manual install.
- **Import fails with an error:** the file may be corrupted or use an unsupported variant; please report it with a sample file.

## Development

```
python build_zip.py                    # builds pdn_import.zip
python pdn_import/pdn_reader.py a.pdn  # print layer info, no Krita needed
```

`pdn_reader.py` is independent of Krita; `pdn_import.py` holds the Krita glue.

## Credits & license

MIT, see [LICENSE](LICENSE). The format knowledge comes from the MIT-licensed [pypdn](https://github.com/addisonElliott/pypdn), the [MS-NRBF specification](https://learn.microsoft.com/openspecs/windows_protocols/ms-nrbf/) and the OpenPDN sources; [pdn2ora](https://github.com/marvin1099/pdn2ora) (AGPL) served as inspiration only, no code was copied.
