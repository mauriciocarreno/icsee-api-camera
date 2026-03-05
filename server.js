const express = require('express');
const multer = require('multer');
const { spawn } = require('child_process');
const fs = require('fs');
const path = require('path');

const app = express();
const port = process.env.PORT || 3012;

// Multer for temporary MP3 upload storage
const uploadDir = path.join(__dirname, 'uploads');
if (!fs.existsSync(uploadDir)) fs.mkdirSync(uploadDir);
const upload = multer({ dest: uploadDir });

let cachedCameraIp = null;
let lastDiscoveryTime = 0;
const CACHE_TTL = 1000 * 60 * 5; // 5 minutes

async function discoverCamera() {
    const now = Date.now();
    if (cachedCameraIp && (now - lastDiscoveryTime < CACHE_TTL)) {
        return cachedCameraIp;
    }

    return new Promise((resolve) => {
        console.log('Iniciando descubrimiento de cámara...');
        const scriptPath = path.join(__dirname, 'scan_camera.py');
        const proc = spawn('python3', [scriptPath]);

        let stdout = '';
        proc.stdout.on('data', (d) => { stdout += d; });

        proc.on('close', (code) => {
            if (code === 0) {
                // Parse output from scan_camera.py
                // Expected output format:
                // Found DVRIP device at:
                // 192.168.0.137
                const lines = stdout.split('\n').map(l => l.trim());
                const ipIndex = lines.findIndex(l => l.includes('Found DVRIP device at:'));
                if (ipIndex !== -1 && lines[ipIndex + 1]) {
                    const ip = lines[ipIndex + 1];
                    console.log(`Cámara detectada automáticamente: ${ip}`);
                    cachedCameraIp = ip;
                    lastDiscoveryTime = Date.now();
                    resolve(ip);
                    return;
                }
            }
            console.log('No se pudo detectar la cámara automáticamente.');
            resolve(null);
        });
    });
}

// --- Request logging ---
app.use((req, res, next) => {
    console.log(`${new Date().toISOString()} - ${req.method} ${req.url}`);
    next();
});

// --- Health endpoint ---
app.get('/health', (req, res) => {
    res.json({ status: 'ok', server_port: port });
});

// --- List MP3 files ---
app.get('/mp3', (req, res) => {
    const mp3Dir = path.join(__dirname, 'mp3_nanobot');

    // Ensure directory exists
    if (!fs.existsSync(mp3Dir)) {
        return res.json({ files: [] });
    }

    fs.readdir(mp3Dir, (err, files) => {
        if (err) {
            console.error(`Error reading directory: ${err}`);
            return res.status(500).json({ error: 'Error reading MP3 directory' });
        }
        const mp3Files = files.filter(file => file.toLowerCase().endsWith('.mp3'));
        res.json({ files: mp3Files });
    });
});

// --- Discover camera ---
app.get('/discover', async (req, res) => {
    // Force discovery by clearing cache if query param ?force=true
    if (req.query.force === 'true') {
        lastDiscoveryTime = 0;
    }
    const ip = await discoverCamera();
    res.json({ cameraIp: ip });
});

// --- Play audio endpoint ---
// POST /play-audio  (multipart form-data, field: "audio")
// Optional query param: ?ip=192.168.0.234  (to target a different camera IP)
app.post('/play-audio', upload.single('audio'), async (req, res) => {
    console.log('--- NUEVA PETICIÓN DE AUDIO ---');

    if (!req.file) {
        return res.status(400).json({
            error: 'No se envió archivo. Usa form-data con campo "audio".'
        });
    }

    const inputPath = req.file.path;
    // Invalidate cached IP to ensure fresh discovery each request
    lastDiscoveryTime = 0;
    let cameraIp = req.query.ip;
    if (!cameraIp) {
        cameraIp = await discoverCamera();
    }
    if (!cameraIp) {
        return res.status(500).json({ error: 'No se pudo determinar la IP de la cámara.' });
    }

    console.log(`Archivo recibido: ${inputPath}, IP destino: ${cameraIp}`);

    const scriptPath = path.join(__dirname, 'send_audio_dvrip.py');
    const proc = spawn('python3', [scriptPath, inputPath, cameraIp]);

    let stdout = '';
    let stderr = '';
    proc.stdout.on('data', (d) => { stdout += d; process.stdout.write(d); });
    proc.stderr.on('data', (d) => { stderr += d; process.stderr.write(d); });

    proc.on('close', (code) => {
        // Clean up uploaded file
        fs.unlink(inputPath, (err) => {
            if (err) console.error(`Error borrando archivo temporal: ${err}`);
        });

        if (code === 0) {
            console.log('Audio enviado correctamente.');
            res.json({ success: true, message: 'Audio enviado al altavoz de la cámara.', log: stdout });
        } else {
            console.error(`send_audio_dvrip.py falló (código ${code})`);
            res.status(500).json({
                success: false,
                error: 'Error al enviar audio a la cámara.',
                stdout,
                stderr
            });
        }
    });
});

app.listen(port, () => {
    console.log(`API de la cámara corriendo en http://localhost:${port}`);
    console.log(`POST /play-audio   form-data, campo: "audio"  (opcional: ?ip=192.168.0.XXX)`);
    console.log(`GET  /mp3          lista de nombres de archivos mp3 disponibles`);
    console.log(`GET  /discover     detectar cámara automáticamente`);
    console.log(`GET  /health       estado del servidor`);
});

process.on('SIGINT', () => process.exit());
process.on('SIGTERM', () => process.exit());
