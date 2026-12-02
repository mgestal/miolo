Miolo VERSION, versión de escritorio para Windows y Mac (la Raspberry se actualiza desde el repositorio).

**Windows 10 y 11 (64 bits)**
- **Miolo-VERSION-windows-x64-setup.exe**: instalador (para tu usuario, no pide permisos de administrador).
- **Miolo-VERSION-windows-x64-portable.zip**: sin instalar; descomprime y abre `Miolo.exe`.
- Windows puede avisar «Windows protegió su PC» porque el programa no está firmado: «Más información» → «Ejecutar de todas formas».

**Mac con chip Apple (M1 o posterior, macOS 14 o posterior)**
- **Miolo-VERSION-macos-arm64.dmg**: abre el .dmg y arrastra Miolo a Aplicaciones.
- La primera vez macOS avisa de que no puede comprobar el desarrollador (la app no está firmada por Apple): clic derecho sobre Miolo → **Abrir** → **Abrir**. Si no aparece esa opción: Ajustes del Sistema → Privacidad y seguridad → «Abrir igualmente».

Incluye llama.cpp LLAMA_TAG (Vulkan y sólo procesador en Windows, Metal en Mac) y, en Mac, MLX para los modelos en formato de Apple.
