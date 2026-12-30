// What this browser can play, as a Jellyfin DeviceProfile.
//
// The goal stays the project's: never make the old server re-encode the video.
// - A file the browser plays as is (MP4 with H.264/HEVC) is read directly (Direct Play).
// - Otherwise (MKV, DTS, TrueHD…) the server re-packages it as HLS: the video stream is
//   copied untouched, only the container changes and, if needed, the audio is converted
//   (cheap). HEVC is listed in the HLS codecs so it is copied, not converted to H.264.
// - Text subtitles are converted by the server to WebVTT files (cheap). Image subtitles (PGS) would have to be
//   burnt into the video (heavy): they are offered with a warning only.

const MAX_BITRATE = 200_000_000;

function canPlay(video, type) {
  try {
    return video.canPlayType(type) !== "";
  } catch {
    return false;
  }
}

/** Codecs this browser decodes, probed with canPlayType (pass a <video> element). */
export function probeCodecs(video) {
  const mp4 = (c) => canPlay(video, `video/mp4; codecs="${c}"`);
  const audio = (c) => canPlay(video, `audio/mp4; codecs="${c}"`);
  return {
    h264: mp4("avc1.640029"),
    hevc: mp4("hvc1.2.4.L153.B0") || mp4("hev1.2.4.L153.B0"),
    av1: mp4("av01.0.08M.10"),
    aac: audio("mp4a.40.2"),
    ac3: audio("ac-3"),
    eac3: audio("ec-3"),
    mp3: audio("mp4a.69") || canPlay(video, "audio/mpeg"),
    flac: audio("fLaC") || audio("flac"),
    opus: audio("Opus") || audio("opus"),
    hls: canPlay(video, "application/vnd.apple.mpegurl") || canPlay(video, "application/x-mpegURL"),
  };
}

/** DeviceProfile for `codecs` (from probeCodecs). */
export function buildProfile(codecs) {
  const video = ["h264", "hevc", "av1"].filter((c) => codecs[c]);
  if (!video.length) video.push("h264");
  const audio = ["aac", "mp3", "ac3", "eac3", "flac", "opus"].filter((c) => codecs[c]);
  if (!audio.length) audio.push("aac");
  // AAC is always accepted in HLS (the server's fallback when it must convert audio).
  const hlsAudio = ["aac", ...audio.filter((c) => ["ac3", "eac3", "mp3"].includes(c))];
  return {
    Name: "JellyPlayer Web",
    MaxStreamingBitrate: MAX_BITRATE,
    MaxStaticBitrate: MAX_BITRATE,
    DirectPlayProfiles: [
      { Container: "mp4,m4v,mov", Type: "Video", VideoCodec: video.join(","), AudioCodec: audio.join(",") },
      ...(codecs.h264 ? [{ Container: "webm", Type: "Video", VideoCodec: "vp8,vp9,av1", AudioCodec: "opus,vorbis" }] : []),
    ],
    TranscodingProfiles: [
      {
        Container: "mp4", // fMP4 segments: needed for HEVC in HLS
        Type: "Video",
        Protocol: "hls",
        VideoCodec: [...new Set(["hevc", "h264", ...video].filter((c) => video.includes(c)))].join(",") || "h264",
        AudioCodec: [...new Set(hlsAudio)].join(","),
        Context: "Streaming",
        MinSegments: 1,
        BreakOnNonKeyFrames: true,
      },
    ],
    ContainerProfiles: [],
    CodecProfiles: [],
    // WebVTT only: <track> (and the iPhone's own player) reads nothing else. Listing SRT or
    // ASS made the server send them as they are, and the subtitles stayed empty; with VTT
    // alone it converts every text subtitle to VTT (cheap, the video is untouched).
    SubtitleProfiles: [{ Format: "vtt", Method: "External" }],
  };
}

/** How a media source returned by PlaybackInfo will be played. */
export function playMethod(source) {
  if (source.SupportsDirectPlay && !source.TranscodingUrl) return "DirectPlay";
  const url = source.TranscodingUrl || "";
  const reasons = (/TranscodeReasons=([^&]*)/.exec(url) || [])[1] || "";
  // The video is re-encoded only when the server says the video itself is not supported.
  const videoEncoded = /Video(Codec|Profile|Level|Resolution|BitDepth|Framerate|Bitrate|RangeType)|SubtitleCodecNotSupported/.test(
    decodeURIComponent(reasons),
  );
  return videoEncoded ? "Transcode" : "DirectStream";
}

/** Jellyfin Index of the audio a plain <video> plays from the original file: the track
 *  flagged default, else the first one; null without audio. Not the source's
 *  DefaultAudioStreamIndex: the server sets it to the track asked for in PlaybackInfo
 *  (or to the account's language), which the file itself does not play. */
export function fileAudioIndex(streams) {
  const audio = (streams || []).filter((s) => s.Type === "Audio" && !s.IsExternal).sort((a, b) => a.Index - b.Index);
  const chosen = audio.find((s) => s.IsDefault) || audio[0];
  return chosen ? chosen.Index : null;
}

/** Jellyfin Index of the audio really played for a source returned by PlaybackInfo: the one
 *  the server puts in its stream (it may not be the one asked for), else the file's own. */
export function playedAudioIndex(source) {
  if (!source.TranscodingUrl) return fileAudioIndex(source.MediaStreams);
  const sent = /[?&]AudioStreamIndex=(\d+)/i.exec(source.TranscodingUrl);
  return sent ? Number(sent[1]) : source.DefaultAudioStreamIndex ?? null;
}
