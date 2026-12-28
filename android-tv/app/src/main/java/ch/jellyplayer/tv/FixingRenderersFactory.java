package ch.jellyplayer.tv;

import android.content.Context;
import android.media.MediaFormat;
import android.os.Handler;

import androidx.annotation.OptIn;
import androidx.media3.common.Format;
import androidx.media3.common.MimeTypes;
import androidx.media3.common.util.UnstableApi;
import androidx.media3.decoder.DecoderInputBuffer;
import androidx.media3.exoplayer.DecoderReuseEvaluation;
import androidx.media3.exoplayer.DefaultRenderersFactory;
import androidx.media3.exoplayer.ExoPlaybackException;
import androidx.media3.exoplayer.FormatHolder;
import androidx.media3.exoplayer.Renderer;
import androidx.media3.exoplayer.mediacodec.MediaCodecSelector;
import androidx.media3.exoplayer.video.MediaCodecVideoRenderer;
import androidx.media3.exoplayer.video.VideoRendererEventListener;

import java.util.ArrayList;
import java.util.List;

/** Media3's renderers, with the HEVC headers corrected just before the box decoder reads them. */
@OptIn(markerClass = UnstableApi.class)
final class FixingRenderersFactory extends DefaultRenderersFactory {
    private final HevcHeaders.Mode mode;
    private final PlayLog log;

    FixingRenderersFactory(Context context, HevcHeaders.Mode mode, PlayLog log) {
        super(context);
        this.mode = mode;
        this.log = log;
    }

    @Override
    protected void buildVideoRenderers(Context context, int extensionRendererMode, MediaCodecSelector selector,
                                       boolean enableDecoderFallback, Handler handler,
                                       VideoRendererEventListener listener, long allowedJoiningTimeMs,
                                       ArrayList<Renderer> out) {
        out.add(new FixingRenderer(new MediaCodecVideoRenderer.Builder(context)
                .setCodecAdapterFactory(getCodecAdapterFactory())
                .setMediaCodecSelector(selector)
                .setAllowedJoiningTimeMs(allowedJoiningTimeMs)
                .setEnableDecoderFallback(enableDecoderFallback)
                .setEventHandler(handler)
                .setEventListener(listener)
                .setMaxDroppedFramesToNotify(MAX_DROPPED_VIDEO_FRAME_COUNT_TO_NOTIFY)));
    }

    private final class FixingRenderer extends MediaCodecVideoRenderer {
        private boolean hevc;
        private boolean logged;

        FixingRenderer(Builder builder) {
            super(builder);
        }

        @Override
        protected DecoderReuseEvaluation onInputFormatChanged(FormatHolder holder) throws ExoPlaybackException {
            Format format = holder.format;
            hevc = format != null && MimeTypes.VIDEO_H265.equals(format.sampleMimeType);
            if (hevc) {
                List<byte[]> data = new ArrayList<>();
                boolean changed = false;
                for (byte[] d : format.initializationData) {
                    byte[] fixed = HevcHeaders.fixStream(d, mode);
                    changed |= fixed != d;
                    data.add(fixed);
                }
                if (changed) holder.format = format.buildUpon().setInitializationData(data).build();
                log.add("hevc headers " + mode + (changed ? ": corrected" : ": nothing to correct"));
            }
            return super.onInputFormatChanged(holder);
        }

        @Override
        protected void onQueueInputBuffer(DecoderInputBuffer buffer) throws ExoPlaybackException {
            if (hevc && buffer.data != null && HevcHeaders.fixBuffer(buffer.data, mode) && !logged) {
                logged = true;
                log.add("hevc headers corrected inside the film too");
            }
            super.onQueueInputBuffer(buffer);
        }

        @Override
        protected void onOutputFormatChanged(Format format, MediaFormat mediaFormat) {
            log.add("decoder output " + mediaFormat);
            super.onOutputFormatChanged(format, mediaFormat);
        }
    }
}
