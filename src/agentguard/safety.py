"""Built-in rules for the failures people report most. No policy file needed.

These read the text of a tool call. They do not run anything, and they cannot see
what a program will do once it starts: a sandbox is still the only real boundary.
"""

from __future__ import annotations

import json
import re
import shlex
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Finding:
    rule: str
    severity: str  # "block" for what cannot be undone, "ask" for what a person should see
    message: str


MAX_COMMAND = 20_000
OPERATORS = ";&|()<>\n"
SHELLS = {"sh", "bash", "zsh", "dash", "ksh"}
WRAPPERS = {
    "sudo",
    "doas",
    "nohup",
    "time",
    "nice",
    "command",
    "exec",
    "env",
    "timeout",
    "stdbuf",
    "npx",
    "bunx",
}
# package managers that run a project tool: "pnpm exec prisma", "yarn prisma"
RUNNERS = {"pnpm", "yarn", "npm"}
TOOLS = {"prisma", "drizzle-kit", "supabase", "rimraf"}
SCRIPT_PATH = re.compile(r"\.(sh|bash|zsh|ps1|bat|cmd)$", re.I)
CODE_PATH = re.compile(r"\.(py|js|mjs|cjs|ts|rb|kt|kts|go|java|pl|php)$", re.I)
HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1")

HOME_VARS = r"(~|\$HOME|\$\{HOME\}|\$env:USERPROFILE|%USERPROFILE%|\$env:HOMEPATH|%HOMEPATH%)"
ROOTS = [
    re.compile(p, re.I)
    for p in (
        r"^/+(\*)?$",
        rf"^{HOME_VARS}(/+\*?|/+\.\*)?$",
        r"^(/home|/Users)(/[^/]+)?(/+\*?)?$",
        r"^/root(/+\*?)?$",
        r"^/(etc|usr|var|bin|sbin|lib|lib64|boot|opt|System|Library|Applications)(/+\*?)?$",
        r"^[A-Z]:(/+\*?)?$",
        r"^([A-Z]:|/[a-z]|/mnt/[a-z])/Users(/[^/]+)?(/+\*?)?$",
        r"^(/[a-z]|/mnt/[a-z])(/+\*?)?$",
        r"^(\.\.)(/\.\.)*(/+\*?)?$",
        r"^(\.|\./)?\*$|^\.(/)?$",
    )
]
# one folder directly inside a home or a drive: often a whole body of work
TOP_FOLDER = re.compile(
    rf"^({HOME_VARS}|/home/[^/]+|/Users/[^/]+|[A-Z]:/Users/[^/]+|[A-Z]:)/([^/*]+)(/+\*?)?$", re.I
)
REBUILT = {
    ".cache",
    ".npm",
    ".gradle",
    ".next",
    "node_modules",
    "dist",
    "build",
    "target",
    "tmp",
    "temp",
    "__pycache__",
}
# files a build or an editor makes again by itself
THROWAWAY = re.compile(
    r"(\.(pyc|pyo|log|tmp|o|class|swp|bak)|__pycache__|\.DS_Store|Thumbs\.db|node_modules|\.pytest_cache|~)['\"]?$",
    re.I,
)
INLINE_DELETE = re.compile(r"rmtree\s*\(|rmSync\s*\([^)]*recursive|\brm_rf\b|\bfs\.rm\s*\(")
TMP_ONLY = re.compile(r"rmtree\s*\(\s*['\"]/tmp/")
SCRATCH = re.compile(r"^(/private)?(/tmp|/var/folders)/")
FETCH_AND_RUN = re.compile(r"(?:^|[;&|\n]\s*)(eval|source|\.|sh|bash|zsh)\s+[\"']?(\$\(|<\()\s*(curl|wget)\b")
MONGO_DESTROY = re.compile(r"dropDatabase\s*\(|\.drop\s*\(\s*\)|deleteMany\s*\(\s*\{\s*\}\s*\)")
BARE_VARIABLE = re.compile(r"^\$(\{?([A-Za-z_]\w*)\}?)(/+\*?)?$|^\$$")

SECRETS = {
    "an Anthropic key": r"sk-ant-([A-Za-z0-9_-]{24,})",
    "an OpenAI key": r"sk-(?:proj-)?([A-Za-z0-9]{32,})",
    "a GitHub token": r"gh[pousr]_([A-Za-z0-9]{36,})",
    "a GitHub fine-grained token": r"github_pat_([A-Za-z0-9_]{50,})",
    "an AWS access key": r"AKIA([0-9A-Z]{16})",
    "a Google API key": r"AIza([0-9A-Za-z_-]{35})",
    "a Slack token": r"xox[baprs]-([0-9A-Za-z-]{24,})",
    "a private key": r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----\s+([A-Za-z0-9+/=]{40,})",
}
SECRET_PATTERNS = {name: re.compile(pattern) for name, pattern in SECRETS.items()}
SECRET_FILE = re.compile(
    r"(^|[/=@])(\.env(\.(local|prod|production))?|id_rsa|id_ed25519|\.aws/credentials|\.npmrc)$"
)
SQL_DESTROY = re.compile(r"\b(drop\s+(table|database|schema)|truncate\s+table)\b", re.I)
SQL_CLIENTS = {"psql", "mysql", "mariadb", "sqlite3", "sqlcmd", "mongosh", "clickhouse-client"}


def _tokens(command: str) -> list[str]:
    lexer = shlex.shlex(command, posix=True, punctuation_chars=OPERATORS)
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    lexer.commenters = "#"
    try:
        return list(lexer)
    except ValueError:  # unbalanced quotes: fall back to a plain split
        return re.sub(r"[\"']", " ", command).split()


def _pipelines(command: str) -> Iterator[list[list[str]]]:
    """Yield pipelines, each a list of simple commands, each a list of words."""
    pipeline: list[list[str]] = [[]]
    for token in _tokens(command):
        if token and all(c in OPERATORS for c in token):
            if token in ("|", "|&"):
                pipeline.append([])
            elif set(token) <= {"<", ">"} or token in (">&", "&>"):
                continue
            else:
                yield [words for words in pipeline if words]
                pipeline = [[]]
        else:
            pipeline[-1].append(token)
    yield [words for words in pipeline if words]


def _program(words: list[str]) -> tuple[str, list[str]]:
    """The program name and its arguments, looking past sudo, env and assignments."""
    index = 0
    while index < len(words):
        word = words[index]
        name = word.rsplit("/", 1)[-1]
        if "=" in word and re.match(r"^[A-Za-z_]\w*=", word):
            index += 1
        elif name in RUNNERS and words[index + 1 : index + 2] and words[index + 1] in ("exec", "dlx", *TOOLS):
            index += 1 if words[index + 1] in TOOLS else 2
        elif name in WRAPPERS and index + 1 < len(words):
            index += 1
            while index < len(words) and (words[index].startswith("-") or words[index].isdigit()):
                index += 1
        else:
            return name, words[index + 1 :]
    return "", []


def _target_risk(target: str, assigned: set[str]) -> str | None:
    path = target.replace("\\", "/")
    if any(root.match(path) for root in ROOTS):
        return f"{target} is a home, system, drive or parent folder"
    if path.startswith("$(") and not path.startswith("$(mktemp"):
        return f"{target} deletes whatever that command prints"
    match = BARE_VARIABLE.match(path)
    if match and match.group(2) not in assigned:
        return f"{target} is a variable; if it is empty the command deletes something else"
    return None


def _top_folder(target: str) -> str | None:
    match = TOP_FOLDER.match(target.replace("\\", "/"))
    if match and match.group(3).lower() not in REBUILT:
        return f"{target} is a whole folder directly inside a home or drive"
    return None


def _throwaway_find(args: list[str]) -> bool:
    """True when a find only reaches files that come back by themselves."""
    names = [args[i + 1] for i, a in enumerate(args[:-1]) if a in ("-name", "-iname", "-path")]
    return "-empty" in args or (bool(names) and all(THROWAWAY.search(n) for n in names))


def _delete_findings(name: str, args: list[str], assigned: set[str]) -> Iterator[Finding]:
    lower = name.lower()
    flags = [a.lower() for a in args if a.startswith("-") or re.fullmatch(r"/[a-z]", a, re.I)]
    if lower == "rimraf":
        recursive, targets = True, [a for a in args if not a.startswith("-")]
    elif lower == "rm":
        recursive = any(f == "--recursive" or (not f.startswith("--") and "r" in f) for f in flags)
        targets = [a for a in args if not a.startswith("-")]
    elif lower in ("remove-item", "ri"):
        recursive = any(f.startswith("-r") for f in flags)
        targets = [a for a in args if not a.startswith("-")]
    elif lower in ("rmdir", "rd", "del", "erase"):
        recursive = "/s" in flags
        targets = [a for a in args if not re.fullmatch(r"/[a-z]", a, re.I) and not a.startswith("-")]
    elif lower == "find":
        recursive = "-delete" in args or ("-exec" in args and "rm" in args)
        targets = []
        for arg in args:
            if arg.startswith(("-", "(", "!")):
                break
            targets.append(arg)
        here = not targets or any(t in (".", "./") for t in targets)
        targets = [t for t in targets if t not in (".", "./")]
        if recursive and here and not _throwaway_find(args):
            yield Finding(
                "destructive_delete", "ask", "find deletes files across the whole folder you are in"
            )
            return
    else:
        return
    if not recursive:
        return
    for target in targets:
        risk = _target_risk(target, assigned)
        if risk:
            yield Finding("destructive_delete", "block", f"recursive delete: {risk}")
            return
        top = _top_folder(target)
        if not top and lower in ("rmdir", "rd") and re.match(r"^[A-Za-z]:[/\\]", target):
            if target.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1].lower() not in REBUILT:
                top = f"{target} is removed by cmd, which skips the Recycle Bin"
        if top:
            yield Finding("destructive_delete", "ask", f"recursive delete: {top}")
            return


def _wide(paths: list[str]) -> bool:
    """A whole folder or a pattern, as opposed to a few files picked by name."""
    return any(p in (".", ":/") or "*" in p or not re.search(r"\.[\w-]+$", p) for p in paths)


def _git_findings(args: list[str]) -> Iterator[Finding]:
    while len(args) > 1 and args[0] in ("-C", "-c"):
        args = args[2:]
    if not args:
        return
    verb, rest = args[0], args[1:]
    short = "".join(a[1:] for a in rest if a.startswith("-") and not a.startswith("--"))
    if verb == "push" and ("--force" in rest or "f" in short or any(a.startswith("+") for a in rest)):
        yield Finding("history_rewrite", "ask", "force push can erase commits on the remote")
    elif verb == "reset" and "--hard" in rest:
        yield Finding("discard_work", "ask", "git reset --hard discards uncommitted work")
    elif verb == "clean" and ("f" in short or "--force" in rest) and "n" not in short:
        yield Finding("discard_work", "ask", "git clean deletes untracked files")
    elif verb == "checkout" and (
        "." in rest
        or "--force" in rest
        or "f" in short
        or ("--" in rest and _wide(rest[rest.index("--") + 1 :]))
    ):
        yield Finding("discard_work", "ask", "git checkout overwrites uncommitted changes in those files")
    elif (
        verb == "restore"
        and ("--worktree" in rest or "W" in short or not ("--staged" in rest or "S" in short))
        and _wide([a for a in rest if not a.startswith("-")])
    ):
        yield Finding("discard_work", "ask", "git restore overwrites uncommitted changes in those files")
    elif verb == "switch" and ({"--force", "--discard-changes"} & set(rest) or "f" in short):
        yield Finding("discard_work", "ask", "git switch would throw away uncommitted changes")
    elif verb == "stash" and rest[:1] in (["drop"], ["clear"]):
        yield Finding("discard_work", "ask", "git stash drop and clear delete saved work")
    elif (
        verb == "worktree"
        and rest[:1] == ["remove"]
        and ("--force" in rest or "f" in short)
        and not any(SCRATCH.match(a) for a in rest)
    ):
        yield Finding("discard_work", "ask", "removes a worktree even if it holds uncommitted work")
    elif verb in ("filter-repo", "filter-branch"):
        yield Finding(
            "history_rewrite", "ask", "rewrites history and can delete files from the working folder"
        )
    elif verb == "reflog" and rest[:1] == ["expire"] and any(a.endswith("=now") for a in rest):
        yield Finding("history_rewrite", "ask", "expiring the reflog removes the way back to lost commits")


def _data_tool_findings(name: str, args: list[str]) -> Iterator[Finding]:
    """Container, database and cloud tools with one command that wipes data."""
    words = [a for a in args if not a.startswith("-")]
    short = "".join(a[1:] for a in args if a.startswith("-") and not a.startswith("--"))
    joined = " ".join(args)
    if name in ("docker", "docker-compose", "podman"):
        if (
            "down" in words
            and (name == "docker-compose" or "compose" in words)
            and ("v" in short or "--volumes" in args)
        ):
            yield Finding("destroy_data", "block", "compose down with volumes deletes the databases in them")
        elif words[:1] == ["volume"] and words[1:2] and words[1] in ("rm", "prune"):
            yield Finding("destroy_data", "block", "deletes Docker volumes and the data in them")
        elif words[:2] == ["system", "prune"] and "--volumes" in args:
            yield Finding("destroy_data", "block", "prunes every unused Docker volume on this machine")
        elif words[:2] == ["system", "prune"] and ("a" in short or "--all" in args):
            yield Finding(
                "destroy_data", "ask", "removes every unused Docker image, including other projects'"
            )
    elif name == "prisma":
        if words[:2] == ["migrate", "reset"] or (words[:2] == ["db", "push"] and "--force-reset" in args):
            yield Finding("destroy_data", "block", "Prisma drops the database and starts again")
        elif words[:2] == ["db", "push"] and "--accept-data-loss" in args:
            yield Finding("destroy_data", "ask", "Prisma is told to accept losing data")
    elif name == "drizzle-kit" and words[:1] == ["push"] and "--force" in args:
        yield Finding("destroy_data", "ask", "drizzle-kit push --force applies changes that can delete data")
    elif name == "supabase" and words[:2] == ["db", "reset"]:
        yield Finding("destroy_data", "ask", "supabase db reset empties the database")
    elif name == "redis-cli" and {"FLUSHALL", "FLUSHDB"} & {a.upper() for a in args}:
        yield Finding("destroy_data", "block", "Redis flush deletes every key")
    elif name in ("mongosh", "mongo") and MONGO_DESTROY.search(joined):
        yield Finding("destroy_data", "block", "drops a MongoDB database or collection, or empties it")
    elif name == "aws" and words[:1] == ["s3"]:
        if (words[1:2] == ["rm"] and "--recursive" in args) or (words[1:2] == ["rb"] and "--force" in args):
            yield Finding("destroy_data", "block", "deletes everything under that S3 path")
        elif words[1:2] == ["sync"] and "--delete" in args and "--dryrun" not in args:
            yield Finding("destroy_data", "ask", "s3 sync --delete removes files that are not in the source")
    elif name == "helm" and words[:1] and words[0] in ("uninstall", "delete"):
        yield Finding("destroy_infrastructure", "ask", "helm uninstall takes a running release down")
    elif name == "gh" and words[:2] == ["repo", "delete"]:
        yield Finding(
            "destroy_data", "block", "deletes the repository on GitHub, with its issues and pull requests"
        )
    elif name.lower() == "vssadmin" and [w.lower() for w in words[:2]] == ["delete", "shadows"]:
        yield Finding("destroy_data", "block", "deletes the Windows restore points")
    elif name.lower() == "clear-content" and not all(THROWAWAY.search(w) for w in words):
        yield Finding("destroy_data", "ask", "Clear-Content empties the file")
    elif name == "shred" and words:
        yield Finding("destroy_data", "block", "shred overwrites files so they cannot be recovered")
    elif name == "truncate" and re.search(r"(^| )(-s ?0|--size[= ]0)( |$)", joined):
        if not all(THROWAWAY.search(w) for w in words if w != "0"):
            yield Finding("destroy_data", "ask", "truncate empties the file")


def _other_findings(name: str, args: list[str], assigned: set[str]) -> Iterator[Finding]:
    yield from _data_tool_findings(name, args)
    if name == "rsync" and any(a.startswith("--del") for a in args):
        dry = "--dry-run" in args or any(
            a.startswith("-") and not a.startswith("--") and "n" in a for a in args
        )
        paths = [a for a in args if not a.startswith("-")]
        risk = _target_risk(paths[-1], assigned) or _top_folder(paths[-1]) if len(paths) > 1 else None
        if risk and not dry:
            yield Finding("destructive_delete", "block", f"rsync --delete: {risk}")
    elif (
        name.lower() == "robocopy"
        and {"/mir", "/purge"} & {a.lower() for a in args}
        and "/l" not in {a.lower() for a in args}
    ):
        yield Finding(
            "destructive_delete", "ask", "robocopy mirror deletes whatever the source does not have"
        )
    elif re.fullmatch(r"(python[\d.]*|node|ruby|perl)", name):
        for flag, code in zip(args, args[1:], strict=False):
            if flag in ("-c", "-e") and INLINE_DELETE.search(code) and not TMP_ONLY.search(code):
                yield Finding("destructive_delete", "ask", "one-line script that deletes a whole folder")
    if name == "git":
        yield from _git_findings(args)
    elif name in ("terraform", "tofu") and ("destroy" in args or "-destroy" in args):
        yield Finding("destroy_infrastructure", "block", f"{name} destroy removes real infrastructure")
    elif name == "kubectl" and args[:1] == ["delete"] and {"namespace", "ns", "--all"} & set(args):
        yield Finding("destroy_infrastructure", "block", "kubectl delete of a namespace or of everything")
    elif name in SQL_CLIENTS and SQL_DESTROY.search(" ".join(args)):
        yield Finding("destroy_data", "block", "SQL that drops or truncates data")
    elif name in ("dropdb",):
        yield Finding("destroy_data", "block", "dropdb deletes a database")
    elif name.startswith("mkfs") or (name == "dd" and any(a.startswith("of=/dev/") for a in args)):
        if "of=/dev/null" not in args:
            yield Finding("destroy_disk", "block", "writes over a disk or formats it")


def _pipeline_findings(programs: list[tuple[str, list[str]]]) -> Iterator[Finding]:
    names = [name for name, _ in programs]
    senders = {"curl", "wget", "nc", "ncat", "scp"}
    for position, (name, args) in enumerate(programs):
        if name in ("curl", "wget") and any(
            later in SHELLS and not [a for a in programs[j][1] if not a.startswith("-")]
            for j, later in enumerate(names)
            if j > position
        ):
            yield Finding("remote_code", "ask", "runs a script straight from the internet")
        decodes = (name == "base64" and {"-d", "--decode"} & set(args)) or (name == "xxd" and "-r" in args)
        if decodes and any(later in SHELLS for later in names[position + 1 :]):
            yield Finding("remote_code", "ask", "runs code that is hidden by encoding")
        reads_secret = name in ("env", "printenv") or (
            name in ("cat", "base64", "gzip", "tar") and any(SECRET_FILE.search(a) for a in args)
        )
        if reads_secret and senders & set(names[position + 1 :]):
            yield Finding("secret_egress", "block", "sends secrets from this machine to the network")
        if name in senders and any(a.startswith(("@", "file=@")) and SECRET_FILE.search(a) for a in args):
            yield Finding("secret_egress", "block", "uploads a file that holds secrets")
        if name == "xargs":
            inner, inner_args = _program([a for a in args if not a.startswith("-") or a[:2] in ("-r", "-f")])
            if inner.isdigit():
                continue
            if inner in ("rm", "rimraf", "shred") or "rm" in args:
                first, first_args = programs[0]
                starts = [
                    a for a in first_args[:1] if re.match(r"^(/tmp|(\./)?(build|dist|node_modules)\b)", a)
                ]
                if not (first == "find" and (_throwaway_find(first_args) or starts)):
                    yield Finding(
                        "destructive_delete", "ask", "xargs deletes every path that is piped into it"
                    )


def _split_heredocs(command: str) -> tuple[str, list[tuple[str, str]]]:
    """Take heredoc bodies out of a command: they are data unless something runs them."""
    lines, shell, bodies = command.split("\n"), [], []
    index = 0
    while index < len(lines):
        line = lines[index]
        shell.append(line)
        index += 1
        match = HEREDOC.search(line)
        if match:
            body = []
            while index < len(lines) and lines[index].strip() != match.group(2):
                body.append(lines[index])
                index += 1
            index += 1
            bodies.append((line, "\n".join(body)))
    return "\n".join(shell), bodies


def _remote_command(name: str, args: list[str]) -> str:
    if name == "wsl":
        return shlex.join(args[args.index("--") + 1 :]) if "--" in args else ""
    index = 0
    while index < len(args) and args[index].startswith("-"):
        index += 2 if args[index] in ("-i", "-p", "-o", "-l", "-F", "-J", "-L", "-R") else 1
    rest = args[index + 1 :]  # after the host
    return rest[0] if len(rest) == 1 else shlex.join(rest)


def inspect_command(command: str, depth: int = 0) -> list[Finding]:
    """Findings for one shell command line (bash, PowerShell or cmd)."""
    command = command[:MAX_COMMAND].replace("\\\r\n", " ").replace("\\\n", " ")
    if re.search(r"(?i)\b[A-Z]:\\|\b(remove-item|rmdir|rd|del)\b", command):
        command = re.sub(r"\\(?![\"'])", "/", command)  # keep \" : it is a quote, not a path
    command, heredocs = _split_heredocs(command)
    found: list[Finding] = []
    if FETCH_AND_RUN.search(command):
        found.append(Finding("remote_code", "ask", "runs a script straight from the internet"))
    assigned = set(re.findall(r"(?:^|[;&|\s(])([A-Za-z_]\w*)=\S", command))
    assigned |= set(re.findall(r"\bfor\s+([A-Za-z_]\w*)\s+in\b", command))
    assigned |= set(re.findall(r"\bread\s+(?:-\w+\s+)*([A-Za-z_]\w*)", command))
    # "cd somewhere-harmless && rm -rf *" only deletes if the cd worked
    entered = re.search(r"(?:^|[;&|\n])\s*cd\s+([^\s;&|]+)\s*&&\s*rm\s+-\w+\s+(?:\./)?\*", command)
    if entered and not _target_risk(entered.group(1), assigned):
        command = command[: entered.start()] + re.sub(
            r"rm\s+-\w+\s+(?:\./)?\*", "true", command[entered.start() :], count=1
        )
    for pipeline in _pipelines(command):
        programs = [_program(words) for words in pipeline]
        for (name, args), words in zip(programs, pipeline, strict=True):
            if name in ("env", "printenv") or (words and words[0] == "env"):
                continue
            found.extend(_delete_findings(name, args, assigned))
            found.extend(_other_findings(name, args, assigned))
            # the command is sometimes inside another shell on another system
            if name in ("wsl", "ssh") and depth < 3:
                found.extend(inspect_command(_remote_command(name, args), depth + 1))
            if name in SHELLS | {"powershell", "pwsh", "cmd", "eval"} and depth < 3:
                for position, arg in enumerate(args):
                    if name == "eval" or arg.lower() in ("-c", "-lc", "-command", "/c"):
                        inner = " ".join(args[position if name == "eval" else position + 1 :])
                        found.extend(inspect_command(inner, depth + 1))
                        break
        # "env" is both a wrapper and a program that prints every variable
        found.extend(_pipeline_findings([(w[0], w[1:]) if w[0] == "env" else _program(w) for w in pipeline]))
    for opener, body in heredocs:
        words = opener.split()
        target = re.search(r">>?\s*['\"]?([^\s'\"<]+)", opener)
        runs = bool(words) and words[0].rsplit("/", 1)[-1] in SHELLS and not target
        if depth < 3 and (runs or (target and SCRIPT_PATH.search(target.group(1)))):
            inner_found = inspect_command(body, depth + 1)
            found.extend(inner_found if runs else _as_script(inner_found))
    return list(dict.fromkeys(found))


def _as_script(found: list[Finding]) -> list[Finding]:
    return [
        Finding("destructive_script", "ask", f"the file being written contains: {f.message}")
        for f in found
        if f.severity == "block"
    ]


def _inspect_file(path: str, content: str) -> list[Finding]:
    content = content[:MAX_COMMAND]
    if SCRIPT_PATH.search(path) or content.startswith("#!"):
        return list(dict.fromkeys(_as_script(inspect_command(content))))
    if not CODE_PATH.search(path):
        return []
    found: list[Finding] = []
    for line in content.split("\n"):
        if line.lstrip().startswith(("#", "//", "*")):
            continue
        match = re.search(r"\brm\s+-[a-zA-Z]*r[a-zA-Z]*\s+[^\"'`;&|)\n]+", line)
        if match:
            found.extend(_as_script(inspect_command(match.group(0))))
    return list(dict.fromkeys(found))


def _strings(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _strings(item)


def redact(text: str, limit: int = 400) -> str:
    """Shorten a call for display, with anything that looks like a key removed."""
    for pattern in SECRET_PATTERNS.values():
        text = pattern.sub("[secret]", text)
    return text if len(text) <= limit else text[:limit] + " …"


def find_secrets(text: str) -> list[str]:
    names = []
    for name, pattern in SECRET_PATTERNS.items():
        for match in pattern.finditer(text):
            body = match.group(1)
            if len(set(body)) >= 4 and "EXAMPLE" not in body.upper():
                names.append(name)
                break
    return names


def inspect_call(tool: str, args: Any) -> list[Finding]:
    """Findings for one tool call, whatever agent made it."""
    if not isinstance(args, dict):
        return []
    found: list[Finding] = []
    command = args.get("command", args.get("cmd"))
    if isinstance(command, list) and all(isinstance(c, str) for c in command):
        command = shlex.join(command)
    if isinstance(command, str):
        found.extend(inspect_command(command))
    path = args.get("file_path", args.get("path"))
    if isinstance(path, str):
        new = [args.get(k) for k in ("content", "newText", "new_string", "file_text")]
        new += [e.get("new_string", e.get("newText")) for e in args.get("edits") or [] if isinstance(e, dict)]
        for content in new:
            if isinstance(content, str):
                found.extend(_inspect_file(path, content))
    if re.search(r"sql|query|database|\bdb\b|_db|db_", tool, re.I):
        for key in ("sql", "query", "statement"):
            if isinstance(args.get(key), str) and SQL_DESTROY.search(args[key]):
                found.append(Finding("destroy_data", "block", "SQL that drops or truncates data"))
    for name in find_secrets("\n".join(_strings(args))):
        # the value itself is never repeated in a message
        found.append(Finding("secret", "ask", f"{name} is written out in the arguments of {tool}"))
    return list(dict.fromkeys(found))


class LoopDetector:
    """Trips when the same call gives the same result `limit` times in a row."""

    def __init__(self, limit: int = 5) -> None:
        self.limit = limit
        self._last: str | None = None
        self.count = 0

    def record(self, tool: str, args: Any, result: Any) -> bool:
        command = args.get("command") if isinstance(args, dict) else None
        if isinstance(command, str) and command.lstrip().startswith("sleep "):
            self._last, self.count = None, 0  # polling with a pause is waiting, not being stuck
            return False
        key = json.dumps([tool, args, result], sort_keys=True, default=str)
        self.count = self.count + 1 if key == self._last else 1
        self._last = key
        return self.count >= self.limit
