import json, os, time, sqlite3
from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from dotenv import load_dotenv
from web3 import Web3
from web3.exceptions import ContractLogicError
from lighthouseweb3 import Lighthouse
from typing import Optional
import io
from difflib import SequenceMatcher
import re

load_dotenv()

RPC = os.environ["LISK_RPC"]
CHAIN_ID = int(os.getenv("CHAIN_ID", "4202"))
CONTRACT_ADDRESS = os.environ["CONTRACT_ADDRESS"]
PRIVATE_KEY = os.environ["PRIVATE_KEY"]
LIGHTHOUSE_API_KEY = os.getenv("LIGHTHOUSE_API_KEY")

# Instancia Web3 (Lisk L2 es EVM/JSON-RPC)
w3 = Web3(Web3.HTTPProvider(RPC))
if not w3.is_connected():
    raise RuntimeError("No se pudo conectar al RPC de Lisk.")

# Cuenta firmante (solo en backend; no expongas la clave)
account = w3.eth.account.from_key(PRIVATE_KEY)
SENDER = account.address

# Cliente Lighthouse para IPFS/Filecoin
lighthouse_client = None
if LIGHTHOUSE_API_KEY:
    lighthouse_client = Lighthouse(token=LIGHTHOUSE_API_KEY)

# Almacenamiento en memoria para nombres de archivos por CID
file_names_storage = {}

# Configuración de la base de datos SQLite
DB_PATH = "registros.db"

def init_database():
    """Inicializa la base de datos SQLite con la tabla de registros"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS registros (
            id INTEGER PRIMARY KEY,
            nombre TEXT NOT NULL,
            pais_procedencia TEXT NOT NULL,
            fecha_registro TEXT NOT NULL,
            numero_expediente TEXT NOT NULL,
            titular TEXT NOT NULL,
            apoderado TEXT NOT NULL,
            seccion_tipo TEXT NOT NULL,
            seccion_texto TEXT NOT NULL,
            pais TEXT NOT NULL,
            autor TEXT NOT NULL,
            timestamp INTEGER NOT NULL,
            tx_hash TEXT,
            block_number INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    conn.commit()
    conn.close()

def clear_database():
    """Limpia todos los registros de la base de datos"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute('DELETE FROM registros')
    conn.commit()
    conn.close()

def insert_registro(registro_data, tx_hash=None, block_number=None):
    """Inserta un registro en la base de datos"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    cursor.execute('''
        INSERT OR REPLACE INTO registros 
        (id, nombre, pais_procedencia, fecha_registro, numero_expediente, 
         titular, apoderado, seccion_tipo, seccion_texto, pais, autor, 
         timestamp, tx_hash, block_number)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (
        registro_data['id'],
        registro_data['nombre'],
        registro_data['pais_procedencia'],
        registro_data['fecha_registro'],
        registro_data['numero_expediente'],
        registro_data['titular'],
        registro_data['apoderado'],
        registro_data['seccion_tipo'],
        registro_data['seccion_texto'],
        registro_data['pais'],
        registro_data['autor'],
        registro_data['timestamp'],
        tx_hash,
        block_number
    ))
    
    conn.commit()
    conn.close()

# Inicializar la base de datos al arrancar
init_database()

# Carga ABI del contrato
with open("abi.json", "r") as f:
    ABI = json.load(f)

contract = w3.eth.contract(address=Web3.to_checksum_address(CONTRACT_ADDRESS), abi=ABI)

# Función utilitaria para convertir códigos de país ISO-2 a bytes2
def to_bytes2(country_code: str) -> bytes:
    """
    Convierte un código de país ISO-2 (ej: 'ES', 'US') a bytes2 (exactamente 2 bytes)
    """
    if len(country_code) != 2:
        raise ValueError(f"Código de país debe ser exactamente 2 caracteres: {country_code}")
    return country_code.encode('utf-8')

class RegistroIn(BaseModel):
    nombre: str = Field(..., min_length=1, max_length=128)
    pais_procedencia: str = Field(..., min_length=2, max_length=2, description="Código de país ISO-2 (ej: 'ES', 'US')")
    fecha_registro: str = Field(..., min_length=1, max_length=128)
    numero_expediente: str = Field(..., min_length=1, max_length=128)
    titular: str = Field(..., min_length=1, max_length=128)
    apoderado: str = Field(..., min_length=1, max_length=128)
    seccion_tipo: str = Field(..., min_length=1, max_length=128)
    seccion_texto: str = Field(..., min_length=1, max_length=2048)
    pais: str = Field(..., min_length=2, max_length=2, description="Código de país ISO-2 (ej: 'ES', 'US')")

app = FastAPI(title="Mini API Lisk + Filecoin")

@app.post("/registro")
def crear_registro(req: RegistroIn):
    try:
        # 1) Construir el TUPLE en el mismo orden del struct
        data_tuple = (
            req.nombre.strip(),
            to_bytes2(req.pais_procedencia.strip()),
            req.fecha_registro.strip(),
            req.numero_expediente.strip(),
            req.titular.strip(),
            req.apoderado.strip(),
            req.seccion_tipo.strip(),
            req.seccion_texto.strip(),
            to_bytes2(req.pais.strip()),
        )

        # 2) Llamar a la función con el tuple (NO dict)
        fn = contract.functions.registrar(data_tuple)

        # 3) Estimar gas y firmar/enviar (v6 usa raw_transaction)
        gas = fn.estimate_gas({"from": SENDER})
        tx = fn.build_transaction({
            "from": SENDER,
            "nonce": w3.eth.get_transaction_count(SENDER),
            "chainId": CHAIN_ID,
            "gas": int(gas * 1.2),
            "maxFeePerGas": w3.to_wei("2", "gwei"),
            "maxPriorityFeePerGas": w3.to_wei("1", "gwei"),
        })
        signed = w3.eth.account.sign_transaction(tx, private_key=PRIVATE_KEY)
        tx_hash = w3.eth.send_raw_transaction(signed.raw_transaction)
        receipt = w3.eth.wait_for_transaction_receipt(tx_hash, timeout=120)
        if receipt.status != 1:
            raise HTTPException(500, "Transacción fallida en Lisk.")
        return {"tx_hash": tx_hash.hex(), "block": receipt.blockNumber}

    except Exception as e:
        raise HTTPException(500, f"Error enviando tx: {e}")

@app.get("/registros")
def listar_registros():
    try:
        nombres, paises_procedencia, fechas_registro, numeros_expediente, titulares, apoderados, secciones_tipo, secciones_texto, paises, autores, ts = contract.functions.all().call()
        registros = []
        for i in range(len(nombres)):
            registros.append({
                "id": i,
                "nombre": nombres[i],
                "pais_procedencia": paises_procedencia[i].decode('utf-8') if paises_procedencia[i] else "",
                "fecha_registro": fechas_registro[i],
                "numero_expediente": numeros_expediente[i],
                "titular": titulares[i],
                "apoderado": apoderados[i],
                "seccion_tipo": secciones_tipo[i],
                "seccion_texto": secciones_texto[i],
                "pais": paises[i].decode('utf-8') if paises[i] else "",
                "autor": autores[i],
                "timestamp": int(ts[i]),
            })
        return {"count": len(registros), "registros": registros}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error leyendo desde Lisk: {e}")


@app.post("/upload")
async def upload_file(file: UploadFile = File(...)):
    """
    Sube un archivo a Filecoin/IPFS y almacena su nombre para descargas futuras
    """
    if not lighthouse_client:
        raise HTTPException(status_code=500, detail="Lighthouse no configurado")
    
    try:
        if not file.filename:
            raise HTTPException(status_code=400, detail="Nombre de archivo requerido")
        
        content = await file.read()
        if not content:
            raise HTTPException(status_code=400, detail="Archivo vacío")
        
        # Subir a Filecoin/IPFS
        temp_file = io.BytesIO(content)
        temp_file.name = file.filename
        upload_result = lighthouse_client.upload(source=temp_file)
        
        # Extraer CID
        if not isinstance(upload_result, dict) or 'data' not in upload_result:
            raise HTTPException(status_code=500, detail="Respuesta inesperada de Lighthouse")
        
        cid = upload_result['data'].get('Hash')
        if not cid:
            raise HTTPException(status_code=500, detail="No se pudo obtener el CID")
        
        # Almacenar nombre del archivo
        file_names_storage[cid] = file.filename
        
        return {
            "success": True,
            "cid": cid,
            "filename": file.filename,
            "size": len(content),
            "url": f"https://{cid}.ipfs.dweb.link/{file.filename}"
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error: {str(e)}")


@app.get("/download/{cid}")
async def download_file(cid: str):
    """
    Descarga un archivo usando su CID con el nombre original
    """
    if not lighthouse_client:
        raise HTTPException(status_code=500, detail="Lighthouse no configurado")
    
    try:
        file_info = lighthouse_client.download(cid)
        if not file_info or len(file_info) < 2:
            raise HTTPException(status_code=404, detail="Archivo no encontrado")
        
        file_content = file_info[0]
        if not isinstance(file_content, bytes):
            raise HTTPException(status_code=400, detail="Archivo no es binario")
        
        # Obtener nombre original
        filename = file_names_storage.get(cid, f"{cid}.bin")
        
        # Crear respuesta de descarga
        file_stream = io.BytesIO(file_content)
        file_stream.seek(0)
        
        return StreamingResponse(
            file_stream,
            media_type="application/octet-stream",
            headers={
                "Content-Disposition": f"attachment; filename=\"{filename}\"",
                "Content-Length": str(len(file_content))
            }
        )
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error: {str(e)}")


@app.get("/info/{cid}")
async def get_file_info(cid: str):
    """
    Obtiene información del archivo subido
    """
    if not lighthouse_client:
        raise HTTPException(status_code=500, detail="Lighthouse no configurado")
    
    try:
        file_info = lighthouse_client.download(cid)
        if not file_info or len(file_info) < 2:
            raise HTTPException(status_code=404, detail="Archivo no encontrado")
        
        file_content = file_info[0]
        metadata = file_info[1] if len(file_info) > 1 else {}
        
        return {
            "success": True,
            "cid": cid,
            "filename": file_names_storage.get(cid, "No disponible"),
            "size": len(file_content) if isinstance(file_content, bytes) else len(str(file_content)),
            "type": "binary" if isinstance(file_content, bytes) else "text",
            "metadata": metadata,
            "download_url": f"/download/{cid}"
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error: {str(e)}")


@app.get("/transaction/{tx_hash}")
def get_transaction_info(tx_hash: str):
    """
    Obtiene información detallada de una transacción específica por su hash
    """
    try:
        # Validar formato del hash
        if not tx_hash.startswith('0x'):
            tx_hash = '0x' + tx_hash
        
        # Obtener información de la transacción
        tx = w3.eth.get_transaction(tx_hash)
        if not tx:
            raise HTTPException(status_code=404, detail="Transacción no encontrada")
        
        # Obtener el receipt de la transacción
        receipt = w3.eth.get_transaction_receipt(tx_hash)
        
        # Obtener información del bloque
        block = w3.eth.get_block(tx.blockNumber)
        
        # Decodificar los logs de eventos si existen
        decoded_logs = []
        if receipt.logs:
            for log in receipt.logs:
                try:
                    # Intentar decodificar como evento Registrado
                    decoded_log = contract.events.Registrado().process_log(log)
                    decoded_logs.append({
                        "event_name": "Registrado",
                        "data": {
                            "id": decoded_log.args.id,
                            "nombre": decoded_log.args.nombre,
                            "pais_procedencia": decoded_log.args.pais_procedencia.decode('utf-8') if decoded_log.args.pais_procedencia else "",
                            "fecha_registro": decoded_log.args.fecha_registro,
                            "numero_expediente": decoded_log.args.numero_expediente,
                            "titular": decoded_log.args.titular,
                            "apoderado": decoded_log.args.apoderado,
                            "seccion_tipo": decoded_log.args.seccion_tipo,
                            "seccion_texto": decoded_log.args.seccion_texto,
                            "pais": decoded_log.args.pais.decode('utf-8') if decoded_log.args.pais else "",
                            "autor": decoded_log.args.autor,
                            "timestamp": decoded_log.args.ts
                        }
                    })
                except Exception as e:
                    # Si no se puede decodificar, agregar como log raw
                    decoded_logs.append({
                        "event_name": "Unknown",
                        "raw_log": log,
                        "decode_error": str(e)
                    })
        
        return {
            "success": True,
            "transaction": {
                "hash": tx_hash,
                "block_number": tx.blockNumber,
                "block_hash": tx.blockHash.hex(),
                "from": tx['from'],
                "to": tx['to'],
                "value": tx.value,
                "gas": tx.gas,
                "gas_price": tx.gasPrice,
                "nonce": tx.nonce,
                "input": tx.input,
                "chain_id": tx.chainId
            },
            "receipt": {
                "status": receipt.status,
                "gas_used": receipt.gasUsed,
                "cumulative_gas_used": receipt.cumulativeGasUsed,
                "effective_gas_price": receipt.effectiveGasPrice,
                "contract_address": receipt.contractAddress,
                "logs_count": len(receipt.logs)
            },
            "block": {
                "number": block.number,
                "hash": block.hash.hex(),
                "timestamp": block.timestamp,
                "gas_limit": block.gasLimit,
                "gas_used": block.gasUsed,
                "miner": block.miner,
                "difficulty": block.get('difficulty', 0),
                "total_difficulty": block.get('totalDifficulty', 0)
            },
            "decoded_logs": decoded_logs
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error obteniendo información de la transacción: {str(e)}")


@app.post("/sync-to-database")
def sync_registros_to_database():
    """
    Sincroniza todos los registros del contrato a la base de datos SQLite
    """
    try:
        # Obtener todos los registros del contrato
        nombres, paises_procedencia, fechas_registro, numeros_expediente, titulares, apoderados, secciones_tipo, secciones_texto, paises, autores, ts = contract.functions.all().call()
        
        # Limpiar la base de datos antes de sincronizar
        clear_database()
        
        registros_sincronizados = 0
        errores = []
        
        for i in range(len(nombres)):
            try:
                registro_data = {
                    "id": i,
                    "nombre": nombres[i],
                    "pais_procedencia": paises_procedencia[i].decode('utf-8') if paises_procedencia[i] else "",
                    "fecha_registro": fechas_registro[i],
                    "numero_expediente": numeros_expediente[i],
                    "titular": titulares[i],
                    "apoderado": apoderados[i],
                    "seccion_tipo": secciones_tipo[i],
                    "seccion_texto": secciones_texto[i],
                    "pais": paises[i].decode('utf-8') if paises[i] else "",
                    "autor": autores[i],
                    "timestamp": int(ts[i])
                }
                
                # Insertar en la base de datos
                insert_registro(registro_data)
                registros_sincronizados += 1
                
            except Exception as e:
                errores.append(f"Error en registro {i}: {str(e)}")
        
        return {
            "success": True,
            "message": f"Sincronización completada",
            "registros_sincronizados": registros_sincronizados,
            "total_registros": len(nombres),
            "errores": errores if errores else None
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error sincronizando registros: {str(e)}")


@app.get("/database/registros")
def get_registros_from_database():
    """
    Obtiene todos los registros desde la base de datos SQLite
    """
    try:
        # Obtener registros del blockchain y guardarlos en la base de datos
        blockchain_data = listar_registros()
        
        # Limpiar base de datos y guardar nuevos datos
        clear_database()
        for registro in blockchain_data["registros"]:
            insert_registro(registro)
        
        return blockchain_data
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error obteniendo registros: {str(e)}")


@app.get("/database/registros/{registro_id}")
def get_registro_by_id(registro_id: int):
    """
    Obtiene un registro específico por ID desde la base de datos SQLite
    """
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT id, nombre, pais_procedencia, fecha_registro, numero_expediente,
                   titular, apoderado, seccion_tipo, seccion_texto, pais, autor,
                   timestamp, tx_hash, block_number, created_at
            FROM registros
            WHERE id = ?
        ''', (registro_id,))
        
        row = cursor.fetchone()
        conn.close()
        
        if not row:
            raise HTTPException(status_code=404, detail="Registro no encontrado")
        
        registro = {
            "id": row[0],
            "nombre": row[1],
            "pais_procedencia": row[2],
            "fecha_registro": row[3],
            "numero_expediente": row[4],
            "titular": row[5],
            "apoderado": row[6],
            "seccion_tipo": row[7],
            "seccion_texto": row[8],
            "pais": row[9],
            "autor": row[10],
            "timestamp": row[11],
            "tx_hash": row[12],
            "block_number": row[13],
            "created_at": row[14]
        }
        
        return {
            "success": True,
            "registro": registro
        }
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error obteniendo registro: {str(e)}")


@app.delete("/database/registros")
def clear_database_endpoint():
    """
    Limpia todos los registros de la base de datos SQLite
    """
    try:
        clear_database()
        return {
            "success": True,
            "message": "Base de datos limpiada correctamente"
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error limpiando base de datos: {str(e)}")


class BusquedaRelacion(BaseModel):
    pais: str = Field(..., min_length=2, max_length=2, description="Código de país ISO-2 (ej: 'ES', 'US')")
    termino: str = Field(..., min_length=1, max_length=100, description="Término a buscar semánticamente")


def calcular_similitud(texto1: str, texto2: str) -> float:
    """
    Calcula la similitud entre dos textos usando SequenceMatcher
    """
    return SequenceMatcher(None, texto1.lower(), texto2.lower()).ratio()


def buscar_terminos_semanticos(texto: str, termino: str) -> float:
    """
    Busca términos semánticos en un texto usando múltiples estrategias
    """
    texto_lower = texto.lower()
    termino_lower = termino.lower()
    
    # 1. Búsqueda exacta
    if termino_lower in texto_lower:
        return 1.0
    
    # 2. Búsqueda por palabras individuales
    palabras_termino = set(re.findall(r'\w+', termino_lower))
    palabras_texto = set(re.findall(r'\w+', texto_lower))
    
    if palabras_termino:
        palabras_coincidentes = len(palabras_termino.intersection(palabras_texto))
        if palabras_coincidentes > 0:
            return palabras_coincidentes / len(palabras_termino)
    
    # 3. Similitud de secuencia
    return calcular_similitud(texto, termino)


@app.post("/obtener-relacion")
def obtener_relacion(busqueda: BusquedaRelacion):
    """
    Busca registros por país y término semántico en la base de datos SQLite
    """
    try:
        # Validar formato del país
        if len(busqueda.pais) != 2:
            raise HTTPException(status_code=400, detail="El país debe ser exactamente 2 caracteres")
        
        # Conectar a la base de datos SQLite
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        
        # Buscar registros que coincidan con el país
        cursor.execute('''
            SELECT id, nombre, pais_procedencia, fecha_registro, numero_expediente,
                   titular, apoderado, seccion_tipo, seccion_texto, pais, autor,
                   timestamp, tx_hash, block_number, created_at
            FROM registros
            WHERE pais_procedencia = ? OR pais = ?
        ''', (busqueda.pais, busqueda.pais))
        
        rows = cursor.fetchall()
        conn.close()
        
        # Filtrar por país y calcular relevancia semántica
        resultados = []
        for row in rows:
            registro = {
                "id": row[0],
                "nombre": row[1],
                "pais_procedencia": row[2],
                "fecha_registro": row[3],
                "numero_expediente": row[4],
                "titular": row[5],
                "apoderado": row[6],
                "seccion_tipo": row[7],
                "seccion_texto": row[8],
                "pais": row[9],
                "autor": row[10],
                "timestamp": row[11],
                "tx_hash": row[12],
                "block_number": row[13],
                "created_at": row[14]
            }
            
            # Calcular relevancia en diferentes campos
            relevancia_nombre = buscar_terminos_semanticos(registro["nombre"], busqueda.termino)
            relevancia_titular = buscar_terminos_semanticos(registro["titular"], busqueda.termino)
            relevancia_apoderado = buscar_terminos_semanticos(registro["apoderado"], busqueda.termino)
            relevancia_seccion = buscar_terminos_semanticos(registro["seccion_tipo"], busqueda.termino)
            relevancia_texto = buscar_terminos_semanticos(registro["seccion_texto"], busqueda.termino)
            
            # Calcular relevancia total (promedio ponderado)
            relevancia_total = (
                relevancia_nombre * 0.3 +      # Nombre tiene mayor peso
                relevancia_titular * 0.25 +    # Titular importante
                relevancia_apoderado * 0.15 +  # Apoderado menos importante
                relevancia_seccion * 0.2 +     # Tipo de sección importante
                relevancia_texto * 0.1         # Texto de sección menos importante
            )
            
            if relevancia_total > 0.1:  # Solo incluir resultados relevantes
                resultados.append({
                    "registro": registro,
                    "relevancia": round(relevancia_total, 3),
                    "detalles_relevancia": {
                        "nombre": round(relevancia_nombre, 3),
                        "titular": round(relevancia_titular, 3),
                        "apoderado": round(relevancia_apoderado, 3),
                        "seccion_tipo": round(relevancia_seccion, 3),
                        "seccion_texto": round(relevancia_texto, 3)
                    }
                })
        
        # Ordenar por relevancia (mayor a menor)
        resultados.sort(key=lambda x: x["relevancia"], reverse=True)
        
        return {
            "success": True,
            "pais_busqueda": busqueda.pais,
            "termino_busqueda": busqueda.termino,
            "total_resultados": len(resultados),
            "resultados": resultados[:20]  # Limitar a 20 resultados más relevantes
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error en búsqueda semántica: {str(e)}")

