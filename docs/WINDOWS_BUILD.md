# Cinephile OS — Windows Desktop Build Instructions (Tauri v2)

Cinephile OS packages the Next.js frontend into a native Windows desktop application using **Tauri v2** (`desktop/src-tauri/`).

## Prerequisites (Windows 10/11)

1. **Node.js 18+**: `https://nodejs.org/`
2. **Rust Toolchain (rustup + cargo)**: `https://rustup.rs/`
3. **Microsoft C++ Build Tools** (Visual Studio Build Tools with "Desktop development with C++")
4. **WebView2 Runtime** (pre-installed on Windows 11; bootstrapper configured in `tauri.conf.json`)
5. **Tauri CLI**:
   ```powershell
   cargo install tauri-cli --version "^2.0"
   ```

## Step 1: Configure Static Export for Desktop Bundle

In `frontend/next.config.mjs`, add `output: "export"` when building the desktop bundle (or point `devUrl` to `http://127.0.0.1:3000` during development).

## Step 2: Run Desktop App in Development

Start the FastAPI backend first:
```powershell
cd backend
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Then launch Tauri dev mode:
```powershell
cd desktop/src-tauri
cargo tauri dev
```

## Step 3: Build Windows Installers (`.msi` and `.exe` NSIS)

```powershell
cd desktop/src-tauri
cargo tauri build
```

Compiled Windows installers will be generated under:
- `desktop/src-tauri/target/release/bundle/msi/`
- `desktop/src-tauri/target/release/bundle/nsis/`
