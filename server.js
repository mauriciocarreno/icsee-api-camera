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

// --- Request logging ---
app.use((req, res, next) => {
    console.log(`${new Date().toISOString()} - ${req.method} ${req.url}`);
    next();
});

// --- Health endpoint ---
app.get('/health', (req, res) => {
    res.json({ status: 'ok', server_port: port });
});

// --- Play audio endpoint ---
// POST /play-audio  (multipart form-data, field: "audio")
// Optional query param: ?ip=192.168.0.234  (to target a different camera IP)
app.post('/play-audio', upload.single('audio'), (req, res) => {
    console.log('--- NUEVA PETICIÓN DE AUDIO ---');

    if (!req.file) {
        return res.status(400).json({
            error: 'No se envió archivo. Usa form-data con campo "audio".'
        });
    }

    const inputPath = req.file.path;
    const cameraIp = req.query.ip || '192.168.0.137';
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
    console.log(`GET  /health       estado del servidor`);
});

process.on('SIGINT', () => process.exit());
process.on('SIGTERM', () => process.exit());
