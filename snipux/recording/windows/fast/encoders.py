"""The graphics cards' own H.264 encoders, in the order they are tried, and
what each needs between `ddagrab` and itself.

`ddagrab` hands over D3D11 textures (BGRA), which never leave the card:

* NVENC and AMF take a D3D11 texture as it is -- ffmpeg's own `ddagrab`
  example encodes with `h264_nvenc` straight off it, and `amfenc.c` wraps a
  D3D11 frame with `CreateSurfaceFromDX11Native`.
* QSV takes its own frames, NV12 for H.264 (`qsvenc_h264.c` lists only
  NV12 and QSV), so the texture is mapped to a QSV frame on the same card
  (`hwmap=derive_device=qsv`) and converted there (`vpp_qsv=format=nv12`).

None of these were run here: they are checked on the user's machine by a
real, tiny encode before anything is recorded with them (`probe.py`).
Software x264 is never one of them: on the CPU it is the same work the Qt
recorder already does, and that recorder needs no ffmpeg.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Encoder:
    codec: str
    # The card's maker, as the user knows it. A brand, so never translated.
    vendor: str
    # Filters after `ddagrab` (and any scaling), before the encoder.
    filters: tuple[str, ...]
    # Quality aimed at when no bitrate is asked for.
    quality: tuple[str, ...]
    # How a bitrate is asked for, as a format of `kbps`.
    bitrate: tuple[str, ...]

    def rate_arguments(self, kbps: int) -> list[str]:
        if kbps <= 0:
            return list(self.quality)
        return [part.format(kbps=kbps, buffer=kbps * 2) for part in self.bitrate]


_PEAK_BITRATE = ("-b:v", "{kbps}k", "-maxrate", "{kbps}k", "-bufsize", "{buffer}k")

NVENC = Encoder(
    codec="h264_nvenc",
    vendor="NVIDIA",
    filters=(),
    quality=("-preset", "p4", "-rc", "vbr", "-cq", "23"),
    bitrate=("-preset", "p4", "-rc", "vbr", *_PEAK_BITRATE),
)
AMF = Encoder(
    codec="h264_amf",
    vendor="AMD",
    filters=(),
    quality=("-quality", "balanced", "-rc", "cqp", "-qp_i", "22", "-qp_p", "24"),
    bitrate=("-quality", "balanced", "-rc", "vbr_peak", *_PEAK_BITRATE),
)
QSV = Encoder(
    codec="h264_qsv",
    vendor="Intel",
    filters=("hwmap=derive_device=qsv", "format=qsv", "vpp_qsv=format=nv12"),
    quality=("-global_quality", "24"),
    bitrate=_PEAK_BITRATE,
)

# NVIDIA first: where a laptop has two cards, the separate one is the one
# that is there for heavy work.
ENCODERS = (NVENC, AMF, QSV)


def listed(encoders_listing: str) -> list[Encoder]:
    """Those `ffmpeg -encoders` names, in trying order. Each row is flags
    then name: ` V....D h264_nvenc   NVIDIA NVENC H.264 encoder`."""
    names = {parts[1] for parts in (line.split() for line in encoders_listing.splitlines())
             if len(parts) >= 2}
    return [encoder for encoder in ENCODERS if encoder.codec in names]


def has_filter(filters_listing: str, name: str) -> bool:
    """Whether `ffmpeg -filters` lists `name`: ` ... scale_d3d11  V->V  ...`."""
    return any(
        len(parts) >= 2 and parts[1] == name
        for parts in (line.split() for line in filters_listing.splitlines())
    )
