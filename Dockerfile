FROM node:22-alpine AS media
WORKDIR /build
COPY build_media_assets.sh build_cinema_ts_assets.sh ./
# Package the pinned TS engine and source/license notices; serving is gated.
RUN sh build_media_assets.sh /vendor && sh build_cinema_ts_assets.sh /vendor/cinema-ts

FROM python:3.13-slim
WORKDIR /app
COPY --from=media /vendor /app/vendor
COPY requirements.txt /app/
RUN pip install --no-cache-dir -r requirements.txt
COPY server.py catalog_store.py catalog_jobs.py provider_registry.py xtream_direct.py source_vault.py secure_backup.py credits.py credits_page.py pix_payload.py operational_diagnostics.py cinema_candidate.py cinema_homologation.py cinema_http_transport.py hls_http_transport.py /app/
# The same reviewed runtime inventory as the dedicated test image, no fixtures.
COPY experimental/cinema_ts_bridge.js experimental/ts_transport.mjs experimental/ts_controls.mjs experimental/ts_runtime_loader.mjs experimental/ts_range_source.mjs experimental/ts_languages.mjs experimental/ts_seek_probe.mjs experimental/ts_dvb_auto_observer.mjs experimental/ts_subtitle_preferences.mjs experimental/ts_subtitle_menu.mjs experimental/ts_dvb_cache_discovery.mjs experimental/ts_dvb_seek_locator.mjs experimental/ts_video_pts.mjs experimental/dvb_subtitle_pipeline.mjs experimental/ts_subtitle_cache_reader.mjs experimental/dvb_subtitle_overlay.mjs experimental/ts_subtitle_pes.mjs experimental/dvb_subtitle_page.mjs experimental/dvb_subtitle_segments.mjs experimental/dvb_subtitle_clut.mjs experimental/dvb_subtitle_region.mjs experimental/dvb_subtitle_pixels.mjs experimental/ts_subtitle_timeline.mjs /app/experimental/
RUN python -m py_compile server.py catalog_store.py catalog_jobs.py provider_registry.py xtream_direct.py source_vault.py secure_backup.py credits.py credits_page.py pix_payload.py operational_diagnostics.py cinema_candidate.py cinema_homologation.py cinema_http_transport.py hls_http_transport.py && python -c "import cinema_candidate as c; from pathlib import Path; assert all((Path('/app/experimental')/m).is_file() for m in c.MODULES)"
# No production opt-in: the existing host and platform identity guards remain mandatory.
ENV WV_BIND=0.0.0.0 PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
CMD ["python", "server.py"]
