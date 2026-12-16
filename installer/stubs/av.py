"""Stands in for PyAV in the built app.

faster-whisper imports PyAV, but only uses it to open audio files, which Kurakani
never does. The real one is large and contains the GPL libraries x264 and x265.
"""
