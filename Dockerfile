FROM node:20-slim

# Instalar dependencias del sistema (Python y FFmpeg)
RUN apt-get update && apt-get install -y \
    python3 \
    ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Copiar archivos de la API
COPY package*.json ./
RUN npm install

COPY . .

# Exponer el puerto de la API
EXPOSE 3012

# Comando para arrancar
CMD ["node", "server.js"]
