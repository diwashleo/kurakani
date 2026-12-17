"""What Kurakani.exe and Kurakani.app run."""

import sys


def self_test_file() -> str | None:
    for argument, value in zip(sys.argv[1:], sys.argv[2:]):
        if argument == "--self-test":
            return value
    return None


def run_helper() -> int | None:
    """macOS: the parts that need a process of their own, see helper_command()."""
    if sys.platform != "darwin" or sys.argv[1:2] != ["--run"]:
        return None
    module = sys.argv[2]
    del sys.argv[1:3]
    if module == "permissions":
        from kurakani import permissions as helper
    elif module == "settings_process":
        from kurakani import settings_process as helper
    else:
        return 2
    return helper.main() or 0


if __name__ == "__main__":
    if sys.platform == "darwin":
        # A library starts a helper of multiprocessing there. Without this, that would
        # be a second Kurakani.
        import multiprocessing

        multiprocessing.freeze_support()
    helper_result = run_helper()
    if helper_result is not None:
        sys.exit(helper_result)

    file = self_test_file()
    if file is not None:
        # Before anything else is imported, so that a missing library is reported.
        from kurakani import selftest

        sys.exit(selftest.run(file))

    from kurakani.main import main

    sys.exit(main())
