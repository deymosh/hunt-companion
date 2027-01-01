"""Fights: NVIDIA clips (or marks on a full-match recording) grouped by time, and the small copy of one
for a chat (clips -> align -> merge -> cuts -> export). This package exports what the app, the watcher
and the tools use.
"""
from hunt_companion.ffmpeg import FFMPEG, FFPROBE, NOWIN, probe_duration, run
from hunt_companion.fights.clips import NAME_RE, OVERLAP_GAP, REC_DIR, Clip, Group, Recording, clip_from_name, group_clips, load_recordings, mark_deaths, scan
from hunt_companion.fights.align import OBS_MIN_CORR, audio_mono, find_offset, lowpass, mix_gain, obs_offset, rec_audio

__all__ = [
    "FFMPEG",
    "FFPROBE",
    "NOWIN",
    "probe_duration",
    "run",
    "NAME_RE",
    "OVERLAP_GAP",
    "REC_DIR",
    "Clip",
    "Group",
    "Recording",
    "clip_from_name",
    "group_clips",
    "load_recordings",
    "mark_deaths",
    "scan",
    "OBS_MIN_CORR",
    "audio_mono",
    "find_offset",
    "lowpass",
    "mix_gain",
    "obs_offset",
    "rec_audio",
]
