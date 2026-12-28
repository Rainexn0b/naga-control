"""Closed-PATH installer command emulation; only fixture files are accessed."""

FAKE = r"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

name = Path(sys.argv[0]).name
args = sys.argv[1:]
root = Path(os.environ["FAKE_ROOT"])
if name in ("sudo", "systemctl", "naga-control.AppImage", "Naga-Control-x86_64.AppImage"):
    try:
        os.fstat(9)
    except OSError:
        pass
    else:
        raise AssertionError("install lock FD leaked to activation/privilege child")
state = json.loads((root / "state.json").read_text())
with (root / "commands.jsonl").open("a") as log:
    log.write(json.dumps([name, *args]) + "\n")
if name == "id":
    print({"-u": state.get("uid", str(os.getuid())), "-un": "desktop-user", "-nG": state["groups"]}[args[0]])
elif name == "installer-helper":
    if args[-1:] == ["--install"]:
        if state.get("gui_appears_during_helper"):
            uid = state.get("uid", str(os.getuid()))
            (root / "unix-sockets").write_text(f"000000: 00000002 00000000 00010000 0001 01 1234 @org.nagacontrol.NagaControl-gui-{uid}\n")
        if state.get("reactivate_during_helper"):
            state["service_state"] = "active"
            (root / "state.json").write_text(json.dumps(state))
    if len(args) == 3 and args[0] == "--version":
        if args[2] == "--preflight":
            print("fake prerequisite preflight: " + " ".join(args))
            sys.exit(state.get("helper_preflight_failure", 0))
        assert args[2] == "--install", args
        print("fake prerequisite called: " + " ".join(args))
        sys.exit(state.get("helper_install_failure", 0))
    elif len(args) == 7 and args[0] == "--family" and args[2] == "--version" and args[4] == "--code-ref":
        family = args[1]
        assert family in ("debian", "fedora", "opensuse"), args
        assert args[6] in ("--preflight", "--install"), args
        if args[6] == "--preflight":
            print("fake native prerequisite preflight: family=" + family + " " + " ".join(args))
            sys.exit(state.get("helper_preflight_failure", 0))
        print("fake native prerequisite called: family=" + family + " " + " ".join(args))
        sys.exit(state.get("helper_install_failure", 0))
    else:
        raise AssertionError(f"unexpected helper args: {args}")
elif name == "curl":
    url = next(arg for arg in args if arg.startswith("https://"))
    if url.endswith("/releases/latest"):
        print("https://github.com/Rainexn0b/naga-control/releases/tag/v0.4.0")
    elif "api.github.com" in url and "/releases?" in url:
        if state.get("releases_api_failure"):
            sys.exit(22)
        target = Path(args[args.index("-o") + 1])
        response = state.get("releases_response", [])
        if isinstance(response, bytes):
            target.write_bytes(response)
        elif isinstance(response, str):
            target.write_text(response)
        else:
            target.write_text(json.dumps(response))
    elif "api.github.com" in url and "/commits/" in url:
        if state.get("api_failure"):
            sys.exit(22)
        target = Path(args[args.index("-o") + 1])
        malformed = state.get("api_malformed")
        if malformed is not None:
            if isinstance(malformed, list):
                target.write_text("\n".join(str(p) for p in malformed) + ("\n" if malformed else ""))
            elif isinstance(malformed, bytes):
                target.write_bytes(malformed)
            else:
                target.write_text(str(malformed))
            sys.exit(0)
        target.write_text(state.get("naga_sha", "a" * 40) + "\n")
    else:
        filename = Path(urlsplit(url).path).name
        if filename == state.get("barrier_file"):
            with (root / "barrier-ready").open("w") as ready:
                ready.write("ready\n")
            with (root / "barrier-release").open() as release:
                release.read()
        target = Path(args[args.index("-o") + 1])
        fixture = root / "remote" / filename
        if filename == "70-naga-control.rules" and state.get("rule_layout"):
            if "/" + state["rule_layout"] + "/udev/" not in url:
                sys.exit(22)
        if filename == "Naga-Control-x86_64.AppImage.sha256" and ("/" + state.get("previous_tag", "unused") + "/") in url:
            if state.get("previous_checksum_unavailable"):
                sys.exit(22)
            if state.get("previous_checksum_text") is not None:
                target.write_text(state["previous_checksum_text"])
                sys.exit(0)
            target.write_text(state["previous_digest"] + "  Naga-Control-x86_64.AppImage\n")
            sys.exit(0)
        if filename == "install_openrazer_native.sh" and state.get("native_helper_download_fail"):
            sys.exit(22)
        if filename in state["download_fail"] or not fixture.is_file():
            sys.exit(22)
        shutil.copyfile(fixture, target)
elif name == "dpkg-query":
    if state.get("dpkg_error"):
        sys.exit(1)
    if state.get("dpkg_malformed") is not None:
        malformed = state["dpkg_malformed"]
        if isinstance(malformed, list):
            print("\n".join(str(p) for p in malformed))
        else:
            print(str(malformed))
        sys.exit(0)
    for pkg, ver in state.get("dpkg_installed", {}).items():
        print(f"install ok installed {pkg} {ver}")
elif name == "rpm":
    if args and args[0] == "-qa":
        if state.get("rpm_error"):
            sys.exit(1)
        if state.get("rpm_malformed") is not None:
            malformed = state["rpm_malformed"]
            if isinstance(malformed, list):
                print("\n".join(str(p) for p in malformed))
            else:
                print(str(malformed))
            sys.exit(0)
        for pkg, ver in state.get("rpm_installed", {}).items():
            print(f"{pkg} {ver}")
    elif args[:2] == ["-q", "--whatprovides"] or (len(args) >= 2 and args[0] == "-q"):
        if state.get("rpm_query_error"):
            sys.exit(1)
        print(state.get("rpm_evr", "6.0.0-1"))
    else:
        raise AssertionError(f"unexpected rpm args: {args}")
elif name in ("apt-get", "dnf", "zypper"):
    sys.exit(state.get(name + "_failure", 0))
elif name == "pacman":
    assert args[0] == "-Q", args
    if len(args) == 1:
        if state.get("pacman_inventory_error"):
            sys.exit(1)
        if state.get("pacman_malformed") is not None:
            malformed = state["pacman_malformed"]
            if isinstance(malformed, list):
                print("\n".join(str(p) for p in malformed))
            else:
                print(str(malformed))
            sys.exit(0)
        for pkg, ver in state["installed"].items():
            print(pkg + " " + ver)
    else:
        assert len(args) == 2, args
        version = state["installed"].get(args[1])
        if version is None:
            sys.exit(1)
        print(args[1] + " " + version)
elif name == "sudo":
    if args[0] == "pacman":
        if args[1] == "-S":
            assert args == ["pacman", "-S", "--needed", "dkms"], args
            failure = state.get("dkms_pacman_failure", 0)
            if failure:
                sys.exit(failure)
            if not state.get("dkms_no_executable"):
                dkms_path = root / "bin/dkms"
                if not dkms_path.is_file():
                    shutil.copyfile(Path(sys.argv[0]), dkms_path)
                    dkms_path.chmod(0o755)
            sys.exit(0)
        assert args[1] == "-U", args
        assert len(args) == 5, args
        assert all(Path(arg).is_file() for arg in args[2:]), args
        sys.exit(state["pacman_failure"])
    elif args[0] == "usermod":
        assert args == ["usermod", "-aG", "openrazer", "desktop-user"], args
    elif args[0] == "install":
        assert args[:3] == ["install", "-m", "644"], args
        assert args[-1] == "/etc/udev/rules.d/70-naga-control.rules", args
        shutil.copyfile(args[3], root / "installed.rules")
    else:
        assert args == ["udevadm", "control", "--reload"], args
        sys.exit(state.get("udev_failure", 0))
elif name == "systemctl":
    if args == ["--user", "show", "--property=Version", "--value"]:
        print("fake systemd")
        sys.exit(state.get("systemd_failure", 0))
    if args == ["--user", "show", "naga-control.service", "--property=ActiveState", "--value"]:
        if state.get("reactivate_after_cleanup") and state.get("stop_count", 0) >= 2:
            state["service_state"] = "active"
            (root / "state.json").write_text(json.dumps(state))
        print(state.get("service_state", "inactive"))
        sys.exit(0)
    if args == ["--user", "show", "naga-control.service", "--property=UnitFileState", "--value"]:
        print(state.get("unit_state", ""))
        sys.exit(0)
    assert args in [["--user", "daemon-reload"],
                     ["--user", "enable", "openrazer-daemon.service"],
                     ["--user", "enable", "naga-control.service"],
                     ["--user", "enable", "--runtime", "naga-control.service"],
                     ["--user", "disable", "naga-control.service"],
                     ["--user", "disable", "--now", "naga-control.service"],
                     ["--user", "stop", "naga-control.service"],
                     ["--user", "start", "naga-control.service"],
                     ["--user", "enable", "--now", "naga-control.service"]], args
    if state["unit_failure"] and args[1] == state["unit_failure"]:
        if state.get("unit_failure_once"):
            state["unit_failure"] = ""
            (root / "state.json").write_text(json.dumps(state))
        sys.exit(1)
    if args[1] == "stop" or (args[1] == "disable" and "--now" in args):
        if args[1] == "stop":
            state["stop_count"] = state.get("stop_count", 0) + 1
        state["service_state"] = state.get("stop_state", "inactive")
        if args[1] == "stop" and state.get("mutate_image_on_stop"):
            target = root / "home/.local/bin/naga-control.AppImage"
            if target.is_file():
                with target.open("ab") as mutated:
                    mutated.write(b"\n# stop-time mutation\n")
    elif args[1] == "start" or "--now" in args:
        state["service_state"] = "active"
    if args[1] == "enable" and "naga-control.service" in args:
        state["unit_state"] = "enabled-runtime" if "--runtime" in args else "enabled"
    elif args[1] == "disable":
        state["unit_state"] = "disabled"
    (root / "state.json").write_text(json.dumps(state))
elif name == "busctl":
    assert args == ["--user", "status"], args
    sys.exit(state.get("bus_failure", 0))
elif name == "uname":
    print({"-s": state.get("os", "Linux"), "-m": state.get("arch", "x86_64"), "-r": "fake-kernel"}[args[0]])
elif name == "ldconfig":
    assert args == ["-p"], args
    if not state.get("fuse_library_missing"):
        print("libfuse.so.2 (libc6," + state.get("fuse_library_arch", "x86-64") + ") => " + str(root / "libfuse.so.2"))
elif name == "stat":
    if args[:2] == ["-c", "%Y"]:
        fail = state.get("stat_Y_fail", "")
        if fail == "all" or (isinstance(fail, str) and fail and len(args) > 2 and fail in args[2]):
            sys.exit(1)
        sys.exit(subprocess.run([os.environ["SAFE_STAT"], *args], check=False).returncode)
    if args[:2] in (["-Lc", "%d:%i"], ["-Lc", "%a"], ["-c", "%u"], ["-Lc", "%s"], ["-c", "%s"]):
        sys.exit(subprocess.run([os.environ["SAFE_STAT"], *args], check=False).returncode)
    else:
        assert args[:2] == ["-c", "%F"], args
        print("character special file" if not state.get("fuse_runtime_missing") else "regular file")
elif name == "dkms":
    assert args == ["status", "-m", "openrazer-driver", "-v", "3.12.1.pr2904.fix3", "-k", "fake-kernel", "-a", "x86_64"], args
    if state.get("dkms_status_failure"):
        sys.exit(state["dkms_status_failure"])
    print(state.get("dkms_status", "openrazer-driver/3.12.1.pr2904.fix3, fake-kernel, x86_64: installed"))
elif name in ("install", "udevadm", "cc", "make", "clang", "ld.lld", "llvm-ar", "llvm-nm", "llvm-objcopy", "llvm-objdump", "llvm-readelf", "llvm-strip"):
    raise AssertionError("preflight must only discover tools, never build")
elif name in ("system-python3", "python", "python3"):
    assert args[:2] == ["-I", "-B"], args
    if "-c" in args:
        code = args[args.index("-c") + 1]
        if "NAGA_RELEASE_CANDIDATE_JSON_V1" in code:
            sys.exit(subprocess.run([sys.executable, *args], check=False).returncode)
        if "sys.stdin.buffer.read" in code:
            proc = subprocess.run(
                [sys.executable, "-I", "-B", "-c", code], input=sys.stdin.buffer.read()
            )
            sys.exit(proc.returncode)
        if "sys.exit(0 if sys.version_info" in code:
            version = tuple(int(part) for part in state["host_python"].split(".")) if state["host_python"][0].isdigit() else ()
            if "(3, 10)" in code:
                sys.exit(0 if version >= (3, 10) else 1)
            sys.exit(0 if version >= (3, 9) else 1)
        elif "sys.version_info" in code:
            print(state["host_python"] if name == "system-python3" else state["venv_python"])
        elif "PathFinder" not in code:
            sys.exit(subprocess.run([sys.executable, *args], check=False).returncode)
        else:
            assert "PathFinder" in code, code
            if "OFFER-PROBE" in code:
                if state.get("python_discover_error"):
                    sys.exit(1)
                if state.get("offer_malformed") is not None:
                    malformed = state["offer_malformed"]
                    if isinstance(malformed, list):
                        print("\n".join(malformed))
                    else:
                        print(malformed)
                elif state.get("python_unknown"):
                    print("OFFER-PROBE unknown")
                else:
                    root = state.get("python_root", False)
                    client = state.get("python_client", False)
                    daemon = state.get("python_daemon", False)
                    print(f"OFFER-PROBE openrazer={root} client={client} daemon={daemon}")
            elif state.get("python_discover_error"):
                sys.exit(1)
            elif state.get("python_unknown"):
                print("Host import discoverability: unknown")
            else:
                client = state.get("python_client", True)
                daemon = state.get("python_daemon", True)
                print(f"Host import discoverability: openrazer.client={client}, openrazer_daemon={daemon}")
    else:
        assert name == "system-python3", "installer helpers must use the absolute system interpreter"
        sys.exit(subprocess.run([sys.executable, *args], check=False).returncode)
elif name == "bsdtar":
    filename = Path(args[1]).name
    metadata = state["metadata"][filename]
    if args[0] == "-tf":
        print("\n".join(metadata["members"]))
    else:
        assert args[0] == "-xOf" and args[2] == "--", args
        member = args[3].removeprefix("./")
        assert member in [".PKGINFO", "usr/share/doc/" + metadata["role"] + "/source-commit"], args
        print(metadata["pkginfo"] if member == ".PKGINFO" else metadata["stamp"], end="")
elif name == "cat":
    if args and args[0].startswith("/usr/share/doc/"):
        stamp = state["stamps"].get(Path(args[0]).parent.name)
        if stamp is None:
            sys.exit(1)
        print(stamp)
    else:
        sys.exit(subprocess.run([os.environ["SAFE_CAT"], *args], check=False).returncode)
elif name in ("naga-control.AppImage", "Naga-Control-x86_64.AppImage"):
    if args == ["--uninstall"]:
        sys.exit(0)
    assert args[0] == "--install", args
    expected_prefix = root / "home/.local/bin/naga-control.AppImage"
    actual_prefix = Path(args[args.index("--exec-prefix") + 1])
    assert actual_prefix == expected_prefix or actual_prefix.resolve() == expected_prefix.resolve(), args
    home = Path(args[args.index("--home") + 1])
    assert home.is_relative_to(root / "temporary"), args
    manager = "systemd"
    if "--service-manager" in args:
        manager = args[args.index("--service-manager") + 1]
        assert manager in ("systemd", "session"), args
    if manager == "session" and state.get("session_unsupported"):
        print("error: unknown argument: --service-manager", file=sys.stderr)
        sys.exit(2)
    if manager == "session":
        assert "--config-home" in args, args
        config_home = Path(args[args.index("--config-home") + 1])
        assert config_home.is_relative_to(root / "temporary"), args
        assert "--udev-dir" in args, args
        udev_dir = Path(args[args.index("--udev-dir") + 1])
        assert udev_dir.is_relative_to(root / "temporary"), args
        prefix = str(actual_prefix)
        dbus_target = home / ".local/share/dbus-1/services/org.nagacontrol.Service1.service"
        dbus_target.parent.mkdir(parents=True, exist_ok=True)
        dbus_target.write_text("[D-BUS Service]\nName=org.nagacontrol.Service1\nExec=" + prefix + " service\n")
        dbus_target.chmod(0o644)
        auto_target = config_home / "autostart/org.nagacontrol.Service.desktop"
        auto_target.parent.mkdir(parents=True, exist_ok=True)
        auto_target.write_text("[Desktop Entry]\nType=Application\nName=Naga Control background service\nExec=" + prefix + " service\nHidden=false\nX-NagaControl-Service=true\n")
        auto_target.chmod(0o644)
        files = [".local/share/applications/org.nagacontrol.NagaControl.desktop"]
        files += [f".local/share/icons/hicolor/{s}x{s}/apps/org.nagacontrol.NagaControl.png" for s in (64, 128, 256, 512)]
        for relative in files:
            target = home / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("new fake integration\n")
            target.chmod(0o644)
        udev_dir.mkdir(parents=True, exist_ok=True)
        (udev_dir / "70-naga-control.rules").write_text("fake staged rule\n")
        sys.exit(state.get("integration_failure", 0))
    files = [".config/systemd/user/naga-control.service",
             ".local/share/dbus-1/services/org.nagacontrol.Service1.service",
             ".local/share/applications/org.nagacontrol.NagaControl.desktop"]
    files += [f".local/share/icons/hicolor/{s}x{s}/apps/org.nagacontrol.NagaControl.png" for s in (64, 128, 256, 512)]
    for relative in files:
        target = home / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("new fake integration\n")
        target.chmod(0o644)
    if "--udev-dir" in args:
        udev_dir = Path(args[args.index("--udev-dir") + 1])
        udev_dir.mkdir(parents=True, exist_ok=True)
        (udev_dir / "70-naga-control.rules").write_text("fake staged rule\n")
    sys.exit(state.get("integration_failure", 0))
else:
    raise AssertionError(name)
"""
