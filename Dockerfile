# blackout.network public web node (Render free web service). Data arrives from the box via /internal/sync (render_sync.py).
FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PORT=10000 TZ=America/New_York
# t353: one malloc arena pair instead of 8 per CPU; the threaded server otherwise fragments memory past the free plan's 512 MB
ENV MALLOC_ARENA_MAX=2
RUN useradd --create-home --uid 10001 bn
WORKDIR /workspace/blackout
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt && rm /tmp/requirements.txt
COPY app/ /workspace/blackout/
# Lowercase-b mark (Matt, Dec 1 2026 t134u-t136u): raster favicon/PWA icons from a text base64 master.
RUN cd /workspace/blackout && python3 install_white_b_icons.py
# Global Sources directory: build the SQLite/FTS index from the committed gzipped NDJSON shards (no network needed at build time)
RUN cd /workspace/blackout && python3 sources_directory.py --build
# Wire archive 2000-2024 (Nov 27 2026, pt1974u): read-only SQLite built from the committed shards; lives in the image, not in the deploy handoff
RUN cd /workspace/blackout && python3 archive_wire.py --build
# X / Twitterbot share cards (Dec 3 2026, Matt t447u/t448u): frame all 195 approved /og/topic cards once at build time, so a request is a file read
# (a cold 4096x4096 decode + resize inside Twitterbot's request took 2-5+ s on the 1-vCPU web service, and X then posted the link with no image).
# Fail-soft: if the bake fails the image still builds and topic_og frames cards on demand as before.
RUN cd /workspace/blackout && python3 bake_og_topic_cards.py || echo 'og topic bake failed: cards will be framed on demand'
RUN mkdir -p logs snapshots static/vsubs video_subs newsletter_outbox && chown -R bn:bn /workspace
# Location-accuracy guard (Matt, Nov 23 2026): fail the image build so a bad pin change never deploys.
RUN cd /workspace/blackout && BN_PLACES_DB=/tmp/story_places_test.db python3 -m unittest tests.test_location_guard tests.test_map_pins tests.test_pg_durable
USER bn
EXPOSE 10000
CMD ["python3", "render_app.py"]
