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
COPY server.py android_ota.py android_ota_ui.py catalog_store.py catalog_jobs.py provider_registry.py xtream_direct.py source_vault.py secure_backup.py credits.py credits_page.py pix_payload.py operational_diagnostics.py tv_media_relay.py vod_remux.py vod_remux_http.py vod_catalog_fallback.py home_curator.py home_snapshot.py playlist_expiry.py artwork_thumbs.py parental_categories.py admin_multiplatform.py admin_v2_page.py customer_whatsapp.py android_device_cloud.py device_identity.py mac_admin_password.py mac_admin_password_page.py movie_details.py movie_favorites.py profile_cloud.py movie_details_ui.py movie_details_integration.py msx_cinema_shell.py msx_intent_search.py msx_live_performance.py msx_series_cinema.py tv_parity_home.py tv_parity_player.py tv_parity_catalog.py tv_parity_series.py /app/
RUN python -m py_compile server.py catalog_store.py catalog_jobs.py provider_registry.py xtream_direct.py source_vault.py secure_backup.py credits.py credits_page.py pix_payload.py operational_diagnostics.py tv_media_relay.py vod_remux.py vod_remux_http.py vod_catalog_fallback.py home_curator.py home_snapshot.py playlist_expiry.py artwork_thumbs.py parental_categories.py admin_multiplatform.py admin_v2_page.py customer_whatsapp.py android_device_cloud.py device_identity.py mac_admin_password.py mac_admin_password_page.py movie_details.py movie_favorites.py profile_cloud.py movie_details_ui.py movie_details_integration.py msx_cinema_shell.py msx_intent_search.py msx_live_performance.py msx_series_cinema.py tv_parity_home.py tv_parity_player.py tv_parity_catalog.py tv_parity_series.py
ENV WV_BIND=0.0.0.0 PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
CMD ["python", "server.py"]
