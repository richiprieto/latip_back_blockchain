#!/usr/bin/env python3
"""
Script de prueba para el endpoint de subida a Filecoin
"""

import requests
import os

def test_upload():
    """Prueba el endpoint de subida"""
    
    # URL de la API (ajusta según tu configuración)
    api_url = "http://localhost:8000/upload"
    
    # Crear un archivo de prueba
    test_content = "Este es un archivo de prueba para Filecoin\n" * 10
    test_filename = "test_file.txt"
    
    with open(test_filename, "w") as f:
        f.write(test_content)
    
    try:
        # Subir archivo
        with open(test_filename, "rb") as f:
            files = {"file": (test_filename, f, "text/plain")}
            response = requests.post(api_url, files=files)
        
        if response.status_code == 200:
            result = response.json()
            print("✅ Archivo subido exitosamente!")
            print(f"📁 CID: {result['cid']}")
            print(f"🔗 URL: {result['url']}")
            print(f"📊 Tamaño: {result['size']} bytes")
        else:
            print(f"❌ Error: {response.status_code}")
            print(response.text)
            
    except Exception as e:
        print(f"❌ Error de conexión: {e}")
    
    finally:
        # Limpiar archivo de prueba
        if os.path.exists(test_filename):
            os.remove(test_filename)

if __name__ == "__main__":
    print("🚀 Probando endpoint de subida a Filecoin...")
    test_upload() 