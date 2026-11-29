FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 VALORO_ENV=production
WORKDIR /app
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && groupadd --system valoro \
    && useradd --system --gid valoro valoro \
    && mkdir -p /srv/valoro/static /srv/valoro/media \
    && chown -R valoro:valoro /srv/valoro
COPY backend .
ENV STATIC_ROOT=/srv/valoro/static MEDIA_ROOT=/srv/valoro/media
USER valoro
EXPOSE 8000
CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--workers", "3", "--threads", "2", "--timeout", "30", "wsgi:application"]
