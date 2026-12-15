# MUTHU AI - USB setup (Phase 13)

One-time, on the laptop WITH internet:

1. Pendrive insert pannu (16 GB+, 5 GB free venum).
2. Project folder la `Setup_USB.bat` double-click pannu (or `python setup_usb.py`).
3. Questions: pendrive drive confirm -> `YES`, model choose (1 = fast 1.5B, 2 = smarter 3B).
4. Mudinjadhum "Self-check" ALL GOOD nu vandha ready.

On any Windows PC (no install, no internet):

- Pendrive insert -> `Start_MUTHU_AI_Silent.bat` double-click.
- `Check_USB.bat` -> health check, `MUTHU_AI\verify_report.txt` generate aagum.

Later updates (new phase zip): unzip project -> `python setup_usb.py --app-only`.

Re-run safe: already finished steps are skipped. Download fail aana, link browser la
open pannitu file-ah `usb_downloads` folder la podu, script marubadiyum run pannu.

If a PC says VCRUNTIME140 / MSVCP140 missing: run `MUTHU_AI\extras\vc_redist.x64.exe` once (needs Admin).
