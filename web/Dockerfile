# JellyPlayer web, served by nginx next to Jellyfin (static files only, no secret inside).
#   docker build -t jellyplayer-web web/
#   docker run -d --name jellyplayer-web --restart unless-stopped -p 8097:80 jellyplayer-web
FROM nginx:1.29-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY index.html manifest.webmanifest /usr/share/nginx/html/
COPY css /usr/share/nginx/html/css
COPY js /usr/share/nginx/html/js
COPY icons /usr/share/nginx/html/icons
