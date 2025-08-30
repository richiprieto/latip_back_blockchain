# Mini API Lisk + Filecoin

API minimalista para interactuar con Lisk L2 (EVM) y subir archivos a IPFS/Filecoin usando Lighthouse.

## Configuración

### Variables de entorno requeridas

Crea un archivo `.env` con las siguientes variables:

```bash
# Lisk RPC endpoint
LISK_RPC=https://rpc.testnet.lisk.com

# Chain ID (default: 4202 para Lisk testnet)
CHAIN_ID=4202

# Dirección del contrato inteligente
CONTRACT_ADDRESS=0x...

# Clave privada para firmar transacciones
PRIVATE_KEY=0x...

# API Key de Lighthouse para subidas a IPFS/Filecoin
# Obtén tu API key gratuita en: https://lighthouse.storage/
LIGHTHOUSE_API_KEY=eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...
```

### Obtener API Key de Lighthouse

1. Ve a [https://lighthouse.storage/](https://lighthouse.storage/)
2. Crea una cuenta gratuita
3. Genera un API key
4. Agrega el API key a tu archivo `.env`

## Endpoints

### POST /upload
Sube un archivo a IPFS/Filecoin usando Lighthouse.

**Request:**
- `file`: Archivo a subir (multipart/form-data)

**Response:**
```json
{
  "success": true,
  "cid": "bafybeigdyrzt5sfp7udm7hu76uh7y26nf3efuylqabf3oclgtqy55fbzdi",
  "filename": "documento.pdf",
  "size": 1024,
  "url": "https://bafybeigdyrzt5sfp7udm7hu76uh7y26nf3efuylqabf3oclgtqy55fbzdi.ipfs.dweb.link/documento.pdf",
  "gateway": "ipfs.dweb.link",
  "provider": "Lighthouse",
  "upload_result": "UploadResult(...)"
}
```

### GET /file/{cid}
Obtiene información de un archivo subido usando su CID.

**Response:**
```json
{
  "success": true,
  "cid": "bafybeigdyrzt5sfp7udm7hu76uh7y26nf3efuylqabf3oclgtqy55fbzdi",
  "uploads": {...}
}
```

### GET /file/{cid}/status
Obtiene el estado del deal de un archivo en la red Filecoin.

**Response:**
```json
{
  "success": true,
  "cid": "bafybeigdyrzt5sfp7udm7hu76uh7y26nf3efuylqabf3oclgtqy55fbzdi",
  "deal_status": {...}
}
```

### GET /download/{cid}
Descarga un archivo usando su CID.

**Response:**
```json
{
  "success": true,
  "cid": "bafybeigdyrzt5sfp7udm7hu76uh7y26nf3efuylqabf3oclgtqy55fbzdi",
  "content": "0x...",
  "metadata": {...},
  "size": 1024
}
```

## Instalación

```bash
# Instalar dependencias
uv sync

# Ejecutar la API
uv run uvicorn app:app --reload
```

## Características

- ✅ Subida de archivos a IPFS/Filecoin via Lighthouse
- ✅ Integración con Lisk L2 (EVM)
- ✅ Validación de archivos
- ✅ URLs de acceso directo a IPFS
- ✅ Manejo de errores robusto
- ✅ Código minimalista y profesional
- ✅ Lighthouse es más rápido y confiable que Web3.Storage
- ✅ Endpoints adicionales para obtener información y descargar archivos
- ✅ Verificación del estado de deals en Filecoin
