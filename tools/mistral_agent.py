"""Mistral patch generator. API key is used only in the generation job."""
import json
import os
import pathlib
import subprocess
import sys
import urllib.request

PATCH = pathlib.Path("agent.patch")

def validate():
    out = subprocess.check_output(["git", "apply", "--numstat", "-z", str(PATCH)])
    if not out:
        raise ValueError("Empty patch")
    for entry in out.split(b"\0"):
        if not entry:
            continue
        parts = entry.decode().split("\t", 2)
        if len(parts) != 3:
            raise ValueError("Unsupported patch")
        path = parts[2]
        if not path.startswith(("src/board/", "tests/board/")) or ".." in pathlib.PurePosixPath(path).parts or not path.endswith(".py"):
            raise ValueError("Disallowed path: " + path)
    subprocess.run(["git", "apply", "--check", str(PATCH)], check=True)

def generate():
    files = ["README.md", "docs/engineering/CAD-V01-ROADMAP.md"]
    files += [str(p) for d in ("src/board", "tests/board") for p in pathlib.Path(d).rglob("*.py")]
    context = ""
    for name in files:
        p = pathlib.Path(name)
        if p.is_file():
            context += "\n--- " + name + " ---\n" + p.read_text()[:18000]
    prompt = ("Make ONE small improvement toward canonical document-to-mesh integration with regression tests. "
              "Use existing APIs. Only modify src/board/ and tests/board/ Python files. "
              "Return only a git unified diff, no markdown. If no safe change, return NO_CHANGE.\n" + context[:100000])
    body = json.dumps({"model": os.environ.get("MISTRAL_MODEL", "mistral-large-latest"),
                       "messages": [{"role": "user", "content": prompt}], "temperature": 0.1}).encode()
    req = urllib.request.Request("https://api.mistral.ai/v1/chat/completions", data=body,
        headers={"Authorization": "Bearer " + os.environ["MISTRAL_API_KEY"], "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=180) as response:
        result = json.load(response)["choices"][0]["message"]["content"].strip()
    if result == "NO_CHANGE":
        raise SystemExit("No safe change proposed")
    if result.startswith(chr(96)*3):
        result = "\n".join(result.splitlines()[1:-1])
    PATCH.write_text(result + "\n")
    validate()

if __name__ == "__main__":
    if sys.argv[1:] == ["generate"]:
        generate()
    elif sys.argv[1:] == ["validate"]:
        validate()
    else:
        raise SystemExit("Usage: mistral_agent.py generate|validate")
