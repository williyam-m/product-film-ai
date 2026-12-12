from .base import BeatResult, EnvResolver, Recorder, Step, StepError, Target


def make_recorder(kind: str, env: EnvResolver) -> Recorder:
    if kind == "web":
        from .web import WebRecorder

        return WebRecorder(env)
    if kind == "terminal":
        from .terminal import TerminalRecorder

        return TerminalRecorder(env)
    if kind == "electron":
        from .electron import ElectronRecorder

        return ElectronRecorder(env)
    raise StepError(f"Unsupported kind {kind!r}. product-film-ai records 'web', 'electron' and 'terminal' apps.")


__all__ = ["BeatResult", "EnvResolver", "Recorder", "Step", "StepError", "Target", "make_recorder"]
