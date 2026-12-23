"""Run Gates A–F against fresh local bare repositories; preserve JSON evidence."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import traceback
from cases import CASES as CASES_A
from cases_gate_b import CASES_B
from cases_gate_c import CASES_C
from cases_gate_d import CASES_D
from cases_gate_e import CASES_E
from cases_gate_f import CASES_F
from cases_review import CASES_REVIEW
CASES={**CASES_A,**CASES_B,**CASES_C,**CASES_D,**CASES_E,**CASES_F,**CASES_REVIEW}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases",nargs="*",choices=list(CASES),default=None)
    parser.add_argument("--results",type=Path,default=Path(__file__).parent/"Results")
    args=parser.parse_args()
    args.results.mkdir(parents=True,exist_ok=True)
    root=Path(tempfile.mkdtemp(prefix="run-",dir=args.results.resolve()))
    report={"git":subprocess.check_output(["git","--version"],text=True).strip(),
            "python":platform.python_version(),"platform":platform.platform(),
            "started_utc":datetime.now(timezone.utc).isoformat(),"cases":[]}
    for case in args.cases or CASES:
        case_root=root/case
        case_root.mkdir()
        try:
            note=CASES[case](case_root)
            result={"case":case,"status":"PASS","note":note}
        except Exception as exc:
            result={"case":case,"status":"FAIL","note":str(exc)}
            (case_root/"failure.txt").write_text(traceback.format_exc(),encoding="utf-8")
        report["cases"].append(result)
        (root/"test-results.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
        print(f'{case}: {result["status"]} — {result["note"]}',flush=True)
    report["finished_utc"]=datetime.now(timezone.utc).isoformat()
    (root/"test-results.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    print("Evidence:",root)
    return 0 if all(r["status"]=="PASS" for r in report["cases"]) else 1

if __name__=="__main__":
    sys.exit(main())

