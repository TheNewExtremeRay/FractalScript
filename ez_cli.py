"""
ez_cli.py — FractalScript Terminal & Library Manager

Usage:
    ez              Open interactive terminal (in a new cmd window)
    ez lib <url>    Download and install a .el library
    ez run <file>   Run an .ez script
    ez libs         List installed libraries
    ez help         Show available commands
"""

import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

FRACTALSCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
LIBRARIES_DIR = os.path.join(FRACTALSCRIPT_DIR, "libraries")

# EzLibraryInstaller (eli) remote library hosts
ELI_HOSTS = [
    "eli.extremeteam.online",
    "sc.extremeteam.online",
    "eli.extremteam.online",
    "eli.extreme-team.online",
]
ELI_PATHS = ["libs", "library", "libraries", ""]
ELI_API_LIST = "/api/list"


def _normalize_github_url(url):
    url = url.strip().strip("'\"")
    if "github.com" in url and "/blob/" in url:
        url = url.replace("github.com", "raw.githubusercontent.com").replace("/blob/", "/")
    if "github.com" in url and "/tree/" in url:
        url = url.replace("github.com", "raw.githubusercontent.com").replace("/tree/", "/")
    return url


def install_library(url):
    url = _normalize_github_url(url)
    filename = url.split("/")[-1]
    if not filename.endswith(".el"):
        print(f"  Error: URL must point to a .el file (got '{filename}')")
        return False
    save_path = os.path.join(LIBRARIES_DIR, filename)
    if os.path.exists(save_path):
        print(f"  '{filename}' already installed. Overwriting...")

    GREEN = "\033[32m"
    CYAN = "\033[36m"
    RED = "\033[31m"
    YELLOW = "\033[33m"
    RESET = "\033[0m"

    print(f"{CYAN}  Downloading: {url}{RESET}", end="\r")
    try:
        urllib.request.urlretrieve(url, save_path)
        print()
        print(f"  {GREEN}Downloaded: {url}{RESET}")
    except Exception as e:
        print(f"  {RED}Download failed: {e}{RESET}")
        return False
    try:
        import el_compiler as elc
        data = elc.load_el_file(save_path)
        name = data["info"]["name"] or filename
        count = len(data["commands"])
        print(f"  {GREEN}Installed: {name} ({count} commands) -> {filename}{RESET}")
        return True
    except Exception as e:
        print(f"  {YELLOW}Warning: Installed but failed to validate: {e}{RESET}")
        return True


def _fetch_text(url, timeout=10, accept="*/*"):
    """GET a URL and return its body decoded as text."""
    req = urllib.request.Request(
        url,
        headers={
            "Accept": accept,
            "User-Agent": "EzCLI/1.0 (FractalScript EzLibraryInstaller client)",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def _eli_api_list(host, query=""):
    """GET https://<host>/api/list and return (payload, url), or (None, None)."""
    for base in (f"https://{host}", f"http://{host}"):
        url = f"{base}{ELI_API_LIST}"
        if query:
            url += "?q=" + urllib.parse.quote_plus(query)
        try:
            payload = json.loads(_fetch_text(url, accept="application/json"))
        except urllib.error.HTTPError as e:
            # The Worker answers 500 with a JSON body when its KV binding is
            # missing, so keep that body instead of discarding it.
            try:
                payload = json.loads(e.read().decode("utf-8", errors="replace"))
            except Exception:
                continue
        except Exception:
            continue
        if isinstance(payload, dict):
            return payload, url
    return None, None


def _eli_candidate_urls(name):
    """Build candidate download URLs for an EzLibraryInstaller library name."""
    name = name.strip().strip("'\"")
    if name.lower().endswith(".el"):
        name = name[:-3]
    urls = []
    # Canonical layout from the ELI Worker: GET /libs/<name>.el
    for host in ELI_HOSTS:
        for base in (f"https://{host}", f"http://{host}"):
            urls.append(f"{base}/libs/{name}.el")
    # Alternate / legacy layouts, kept as fallbacks.
    for host in ELI_HOSTS:
        for base in (f"https://{host}", f"http://{host}"):
            for path in ELI_PATHS:
                if path and path != "libs":
                    urls.append(f"{base}/{path}/{name}.el")
            urls.append(f"{base}/{name}.el")
    # de-duplicate while preserving order
    seen = set()
    out = []
    for u in urls:
        if u not in seen:
            seen.add(u)
            out.append(u)
    return out, name


def install_eli_library(name):
    """Install a library from the EzLibraryInstaller (eli.extremeteam.online)."""
    name = (name or "").strip()
    if not name:
        print("  Usage: eli <library-name>")
        return False

    # If a full URL was given, delegate to the generic installer
    if name.lower().startswith(("http://", "https://")):
        return install_library(name)

    urls, lib_name = _eli_candidate_urls(name)
    GREEN = "\033[32m"
    CYAN = "\033[36m"
    RED = "\033[31m"
    YELLOW = "\033[33m"
    RESET = "\033[0m"

    print(f"{CYAN}  EzLibraryInstaller: searching for '{lib_name}'...{RESET}")

    os.makedirs(LIBRARIES_DIR, exist_ok=True)
    save_path = os.path.join(LIBRARIES_DIR, lib_name + ".el")
    last_403 = None
    tried = 0

    for url in urls:
        tried += 1
        try:
            print(f"  {YELLOW}Trying: {url}{RESET}", end="\r")
            sys.stdout.flush()
            req = urllib.request.urlopen(url, timeout=8)
            with req as resp:
                if getattr(resp, "status", 200) != 200:
                    print(f"  {YELLOW}Trying: {url}{RESET}")
                    continue
                data_bytes = resp.read()
            if not data_bytes:
                print(f"  {YELLOW}Trying: {url}{RESET}")
                continue
            with open(save_path, "wb") as f:
                f.write(data_bytes)
            # Validate as .el
            try:
                import el_compiler as elc
                text = data_bytes.decode("utf-8", errors="replace")
                # write decoded text back to keep file consistent
                with open(save_path, "w", encoding="utf-8") as f:
                    f.write(text)
                data = elc.load_el_file(save_path)
                disp = data["info"].get("name") or lib_name
                count = len(data["commands"])
                print(f"  {GREEN}Installed: {disp} ({count} commands) -> {lib_name}.el{RESET}")
                return True
            except Exception as e:
                # Not a valid .el (probably a 404 page) — try next candidate
                print(f"  {YELLOW}Trying: {url}{RESET}")
                continue
        except urllib.error.HTTPError as e:
            code = getattr(e, "code", None)
            if code == 403:
                print(f"  {RED}Blocked (403) at {url} — skipping{RESET}")
                if not last_403:
                    last_403 = url
            else:
                print(f"  {YELLOW}Trying: {url}{RESET}")
            continue
        except Exception as e:
            print(f"  {YELLOW}Trying: {url}{RESET}")
            continue

    print()

    # Clean up any leftover invalid file from a failed attempt
    try:
        if os.path.exists(save_path):
            try:
                import el_compiler as elc
                elc.load_el_file(save_path)
            except Exception:
                os.remove(save_path)
    except Exception:
        pass
    if last_403:
        print(f"  {RED}Note: every reachable ELI URL answered 403 from this machine.{RESET}")
        print(f"  {RED}The file opens in a browser at: {last_403}{RESET}")
    print(f"  {RED}Could not find or install '{lib_name}' from EzLibraryInstaller.{RESET}")
    print(f"  {YELLOW}Tried {tried} candidate URLs.{RESET}")
    return False


def list_eli_libraries(query=""):
    """List the libraries published on ELI by asking its Worker for /api/list."""
    GREEN = "\033[32m"
    CYAN = "\033[36m"
    RED = "\033[31m"
    YELLOW = "\033[33m"
    RESET = "\033[0m"

    query = (query or "").strip()
    suffix = f" matching '{query}'" if query else ""
    print(f"{CYAN}  EzLibraryInstaller: fetching {ELI_API_LIST}...{RESET}")

    api_error = None
    for host in ELI_HOSTS:
        payload, _url = _eli_api_list(host, query)
        if payload is None:
            continue
        if not payload.get("ok"):
            if api_error is None:
                api_error = (host, str(payload.get("error") or "unknown error"))
            continue
        libs = [
            lib for lib in (payload.get("libraries") or [])
            if isinstance(lib, dict) and lib.get("name")
        ]
        if not libs:
            print(f"  {YELLOW}No libraries on ELI{suffix} yet.{RESET}")
            print(f"  {YELLOW}Upload the first one at https://{host}/{RESET}")
            return
        count = payload.get("count", len(libs))
        print(f"  {GREEN}Available libraries{suffix} ({count}) from {host}:{RESET}")
        print()
        for lib in libs:
            name = str(lib.get("name"))
            version = str(lib.get("version") or "1.0.0")
            author = " ".join(str(lib.get("author") or "").split())
            # Some uploads store a whole file in the description: keep one line.
            description = " ".join(str(lib.get("description") or "").split())
            if len(description) > 120:
                description = description[:117].rstrip() + "..."
            size = lib.get("size") or 0
            info = f"v{version}"
            if isinstance(size, (int, float)) and size > 0:
                info += f"  {size / 1024:.1f} KB" if size >= 1024 else f"  {int(size)} B"
            if author:
                info += f"  by {author}"
            print(f"    {GREEN}{name:<20}{RESET} {CYAN}{info}{RESET}")
            if description:
                print(f"      {description}")
        print()
        print(f"  {YELLOW}Install with:{RESET} eli <name>{RESET}")
        return

    if api_error:
        host, error = api_error
        print(f"  {RED}ELI ({host}) could not list libraries: {error}{RESET}")
        if "KV" in error:
            print(f"  {YELLOW}Hint: the Worker needs a KV binding named exactly ELI_KV (namespace 'eli-libs').{RESET}")
        return

    # /api/list is unreachable (offline, blocked, or an older deploy) — scrape.
    print(f"  {YELLOW}{ELI_API_LIST} unreachable, scanning library pages instead...{RESET}")
    found = set()
    for host in ELI_HOSTS:
        for base in (f"https://{host}", f"http://{host}"):
            for path in ("libs", "libraries", ""):
                url = f"{base}/{path}" if path else base
                try:
                    text = _fetch_text(url, timeout=10, accept="text/html")
                except Exception:
                    continue
                for m in re.finditer(r'([A-Za-z0-9_\-]+)\.el', text):
                    found.add(m.group(1))
    if found:
        print(f"  {GREEN}Available libraries:{RESET}")
        for n in sorted(found):
            print(f"    {n}")
        print()
        print(f"  {YELLOW}Install with:{RESET} eli <name>{RESET}")
    else:
        print(f"  {RED}Could not reach EzLibraryInstaller (site may be offline).{RESET}")
        print(f"  {YELLOW}You can still install by name: eli <library-name>{RESET}")


def list_libraries():
    if not os.path.isdir(LIBRARIES_DIR):
        print("  No libraries directory found.")
        return
    libs = []
    for f in sorted(os.listdir(LIBRARIES_DIR)):
        if f == "__init__.py" or f.startswith("_"):
            continue
        if f.endswith(".py") or f.endswith(".el"):
            libs.append(f)
    if not libs:
        print("  No libraries installed.")
        return
    print("  Installed libraries:")
    for lib in libs:
        name = os.path.splitext(lib)[0]
        ext = os.path.splitext(lib)[1]
        print(f"    {name} ({ext[1:]})")


def run_script(filename):
    selector = os.path.join(FRACTALSCRIPT_DIR, "selector.py")
    if not os.path.exists(filename):
        print(f"  File not found: {filename}")
        return
    os.system(f'python "{selector}" "{filename}"')


def show_help():
    GREEN = "\033[32m"
    CYAN = "\033[36m"
    YELLOW = "\033[33m"
    RESET = "\033[0m"

    print(f"  {CYAN}Commands:{RESET}")
    print(f"    {GREEN}lib <url>{RESET}     Install a .el library from URL")
    print(f"    {GREEN}eli <name>{RESET}    Install a library from EzLibraryInstaller (sc.extremeteam.online)")
    print(f"    {GREEN}eli{RESET}           List available libraries on EzLibraryInstaller")
    print(f"    {GREEN}run <file>{RESET}    Run a FractalScript script")
    print(f"    {GREEN}libs{RESET}          List installed libraries")
    print(f"    {GREEN}clear{RESET}         Clear the terminal")
    print(f"    {GREEN}help{RESET}          Show this help message")
    print(f"    {YELLOW}exit{RESET}          Close the terminal")
    print()
    print(f"  {YELLOW}EzLibraryInstaller is a FractalLabs project.{RESET}")
    print(f"  {YELLOW}Feedback: fractallabsisac@gmail.com{RESET}")


def repl():
    GREEN = "\033[32m"
    CYAN = "\033[36m"
    YELLOW = "\033[33m"
    RESET = "\033[0m"

    print()
    print(f"  {CYAN}FractalScript Terminal{RESET}")
    print(f"  {GREEN}Type 'help' for commands.{RESET}")
    print(f"  {YELLOW}ez{RESET}> ", end="")
    while True:
        try:
            raw = input()
        except (EOFError, KeyboardInterrupt):
            print()
            print(f"  {GREEN}Bye!{RESET}")
            break

        cmd = raw.strip()
        if not cmd:
            print(f"  {YELLOW}ez{RESET}> ", end="")
            continue

        parts = cmd.split(None, 1)
        verb = parts[0].lower()
        arg = parts[1] if len(parts) > 1 else ""

        if verb in ("exit", "quit"):
            print(f"  {GREEN}Bye!{RESET}")
            break
        elif verb == "help":
            show_help()
        elif verb == "libs":
            list_libraries()
        elif verb == "lib":
            if not arg:
                print(f"  {YELLOW}Usage: lib <url>{RESET}")
            else:
                install_library(arg)
        elif verb == "eli":
            if not arg:
                list_eli_libraries()
            else:
                install_eli_library(arg)
        elif verb == "run":
            if not arg:
                print(f"  {YELLOW}Usage: run <file.ez>{RESET}")
            else:
                run_script(arg)
        elif verb == "clear":
            os.system("cls" if os.name == "nt" else "clear")
        else:
            print(f"  {YELLOW}Unknown command: '{verb}'. Type 'help' for commands.{RESET}")
        print(f"  {YELLOW}ez{RESET}> ", end="")


def main():
    GREEN = "\033[32m"
    YELLOW = "\033[33m"
    RESET = "\033[0m"

    args = sys.argv[1:]

    if not args:
        repl()
        return

    command = args[0].lower()

    if command == "lib":
        if len(args) < 2:
            print(f"  {YELLOW}Usage: ez lib <url>{RESET}")
            sys.exit(1)
        success = install_library(args[1])
        sys.exit(0 if success else 1)

    elif command == "run":
        if len(args) < 2:
            print(f"  {YELLOW}Usage: ez run <file.ez>{RESET}")
            sys.exit(1)
        run_script(args[1])

    elif command == "eli":
        if len(args) < 2 or args[1].lower() == "list":
            list_eli_libraries()
        else:
            success = install_eli_library(args[1])
            sys.exit(0 if success else 1)

    elif command == "libs":
        list_libraries()

    elif command == "help":
        print("Usage: ez [command]")
        print()
        print("Commands:")
        print("  (no args)           Open interactive terminal")
        print("  lib <url>           Install a .el library from URL")
        print("  eli                 List libraries published on EzLibraryInstaller")
        print("  eli <name>          Install a library from EzLibraryInstaller")
        print("  run <file.ez>       Run a FractalScript script")
        print("  libs                List installed libraries")
        print("  help                Show this help")

    else:
        print(f"  {YELLOW}Unknown command: '{command}'. Type 'ez help' for usage.{RESET}")
        sys.exit(1)


if __name__ == "__main__":
    main()
