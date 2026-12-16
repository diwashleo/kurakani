"""What Kurakani.exe runs."""

import sys


def self_test_file() -> str | None:
    for argument, value in zip(sys.argv[1:], sys.argv[2:]):
        if argument == "--self-test":
            return value
    return None


if __name__ == "__main__":
    file = self_test_file()
    if file is not None:
        # Before anything else is imported, so that a missing library is reported.
        from kurakani import selftest

        sys.exit(selftest.run(file))

    from kurakani.main import main

    sys.exit(main())
