FROM node:22-alpine AS media
WORKDIR /build
COPY build_media_assets.sh .
RUN sh build_media_assets.sh /vendor

FROM python:3.13-slim
WORKDIR /app
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg \
 && rm -rf /var/lib/apt/lists/*
COPY --from=media /vendor /app/vendor
COPY requirements.txt /app/
RUN pip install --no-cache-dir -r requirements.txt
COPY server.py preview5_ota.py host_routing.py home_page.py help_page.py android_ota.py android_ota_ui.py catalog_store.py catalog_jobs.py provider_registry.py provider_http_profiles.py catalog_file_import.py xtream_direct.py source_vault.py secure_backup.py credits.py credits_page.py pix_payload.py operational_diagnostics.py tv_media_relay.py vod_remux.py vod_remux_http.py vod_catalog_fallback.py home_curator.py home_snapshot.py playlist_expiry.py artwork_thumbs.py premium_vod_artwork.py parental_categories.py parental_control.py admin_multiplatform.py admin_v2_page.py customer_whatsapp.py android_device_cloud.py device_identity.py mac_admin_password.py mac_admin_password_page.py movie_details.py movie_favorites.py profile_cloud.py monitoring.py login_alias.py client_pins.py sub_devices.py cinema_watching_presence.py movie_details_ui.py movie_details_integration.py msx_cinema_shell.py msx_legacy_compat.py msx_intent_search.py msx_live_performance.py msx_series_cinema.py tv_parity_home.py tv_parity_player.py tv_parity_catalog.py tv_parity_series.py panel_identity.py legal_pages.py legal_reports.py /app/
COPY vod_grouped_index.py live_station_index.py xmltv_guide.py media_delivery.py public_metadata_cache.py http_delivery.py catalog_limits.py xtream_index.py xtream_sync.py catalog_stream_encoding.py playlist_sync_http.py sync_screen.py catalog_artwork_ui.py catalog_status_layout.py cinema_top10_home.py cinema_live_grid.py cinema_live_premium.py cinema_refino_premium.py cinema_home_live_headers.py cinema_epg_capas_cache.py cinema_fullscreen_osd.py cinema_premium_categories.py cinema_premium_details.py cinema_atualizacao_geral.py cinema_mobile_live_sheet.py cinema_capas_todas.py /app/
COPY admin_pwa.py activate_page.py brand_assets.py login_layout.py nav_iphone.py opening_animation.py opening_animation_vertical.py panel-sw.js panel-192.png panel-512.png /app/
COPY msx_classic.html /app/
# Validate imports from the assembled image, not just Python syntax in the checkout.
RUN test -s vendor/hls.min.js \
 && test -s vendor/mpegts.min.js \
 && test -s vendor/hls.LICENSE \
 && test -s vendor/mpegts.LICENSE \
 && python -m compileall -q /app \
 && python -B -c "import server"
ENV WV_BIND=0.0.0.0 PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
CMD ["python", "server.py"]
