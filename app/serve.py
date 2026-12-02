from __future__ import annotations

import signal


def tolerate_refused_resend() -> None:
    send = signal.raise_signal

    def raise_signal(signalnum):
        try:
            send(signalnum)
        except PermissionError:
            pass

    signal.raise_signal = raise_signal


def main(argv=None) -> None:
    tolerate_refused_resend()
    from uvicorn.main import main as uvicorn_main
    uvicorn_main(args=argv, prog_name="python -m app.serve")


if __name__ == "__main__":
    main()
