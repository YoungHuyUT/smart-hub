with open('shared/auth.py', 'r', encoding='utf-8') as f:
    content = f.read()

old = '''_AUTH_CSS = """
<style>
/* ===== PAGE BACKGROUND ===== */
[data-testid="stAppViewContainer"] {
    background-color: #F8FAFC;
    background-image:
        radial-gradient(circle at 20% 20%, rgba(140, 230, 0, 0.08) 0%, transparent 50%),
        radial-gradient(circle at 80% 80%, rgba(15, 23, 42, 0.04) 0%, transparent 50%);
}
[data-testid="stHeader"] { background: transparent; }
[data-testid="stSidebar"] { display: none; }

/* ===== PHONE FRAME WRAPPER =====
   - 390px width (iPhone 14/15/16 Pro width), centered
   - Full viewport height (100vh)
   - Rounded corners + border + shadow = phone bezel
   - overflow:hidden clips content to rounded corners
   - flex column: [content area] */
[data-testid="stMain"] .block-container,
[data-testid="stMainBlockContainer"] {
    max-width: 390px !important;
    width: 100% !important;
    height: 100vh !important;
    min-height: 100vh !important;
    background-color: #FFFFFF !important;
    margin: 0 auto !important;
    box-sizing: border-box !important;
    overflow: hidden !important;
    box-shadow:
        0 0 0 4px #111315,
        0 0 0 6px #1e1f22,
        0 30px 60px -15px rgba(0, 0, 0, 0.5),
        0 0 0 1px rgba(255,255,255,0.08) inset !important;
    border-radius: 46px !important;
    position: relative;
    display: flex !important;
    flex-direction: column !important;
}

/* ===== NOTCH / DYNAMIC ISLAND (top) ===== */
[data-testid="stMain"] .block-container::before,
[data-testid="stMainBlockContainer"]::before {
    content: "";
    position: absolute;
    top: -6px;
    left: 50%;
    transform: translateX(-50%);
    width: 138px;
    height: 27px;
    background: #000;
    border-radius: 0 0 20px 20px;
    z-index: 100;
    box-shadow:
        0 2px 12px rgba(0,0,0,0.4),
        inset 0 -2px 4px rgba(255,255,255,0.05);
}
[data-testid="stMain"] .block-container::after,
[data-testid="stMainBlockContainer"]::after {
    content: "";
    position: absolute;
    top: -2px;
    left: 50%;
    transform: translateX(-50%);
    width: 8px;
    height: 8px;
    background: #000;
    border-radius: 50%;
    z-index: 101;
    box-shadow:
        40px 0 0 #000,
        20px -2px 0 1px #000,
        -20px -2px 0 1px #000,
        -40px 0 0 #000;
}

/* ===== HOME INDICATOR BAR (bottom of phone frame) ===== */
[data-testid="stMain"] .block-container > div:first-child::before,
[data-testid="stMainBlockContainer"] > div:first-child::before {
    content: "";
    position: absolute;
    bottom: calc(1.5rem + env(safe-area-inset-bottom));
    left: 50%;
    transform: translateX(-50%);
    width: 134px;
    height: 5px;
    background: rgba(0, 0, 0, 0.25);
    border-radius: 3px;
    pointer-events: none;
    z-index: 50;
}

/* ===== CONTENT AREA (scrollable, flex:1) =====
   - flex:1 fills space between top and bottom
   - overflow-y:auto enables scrolling INSIDE phone frame
   - min-height:0 REQUIRED for flex child scrolling */
[data-testid="stMain"] .block-container > div:first-child {
    flex: 1 0 auto !important;
    overflow-y: auto !important;
    overflow-x: hidden !important;
    padding: 1.5rem 1.25rem calc(2.5rem + env(safe-area-inset-bottom)) !important;
    min-height: 0 !important;
    -webkit-overflow-scrolling: touch;
    scrollbar-width: thin;
    scrollbar-color: rgba(0,0,0,0.15) transparent;
}
[data-testid="stMain"] .block-container > div:first-child::-webkit-scrollbar {
    width: 4px;
}
[data-testid="stMain"] .block-container > div:first-child::-webkit-scrollbar-track {
    background: transparent;
}
[data-testid="stMain"] .block-container > div:first-child::-webkit-scrollbar-thumb {
    background: rgba(0,0,0,0.15);
    border-radius: 2px;
}

[data-testid="stMain"] .block-container * { box-sizing: border-box !important; }

/* ===== BUTTON STYLES ====='''

new = '''_AUTH_CSS = """
<style>
/* ===== PAGE BACKGROUND ===== */
[data-testid="stAppViewContainer"] {
    background-color: #F8FAFC;
    background-image:
        radial-gradient(circle at 20% 20%, rgba(140, 230, 0, 0.08) 0%, transparent 50%),
        radial-gradient(circle at 80% 80%, rgba(15, 23, 42, 0.04) 0%, transparent 50%);
}
[data-testid="stHeader"] { background: transparent; }
[data-testid="stSidebar"] { display: none; }

/* ===== PHONE FRAME WRAPPER =====
   - 440px width, centered
   - Full viewport height (100vh)
   - Rounded corners + border + shadow = phone bezel
   - overflow:hidden clips content to rounded corners
   - flex column: [content area] */
[data-testid="stMain"] .block-container,
[data-testid="stMainBlockContainer"] {
    max-width: 440px !important;
    width: 100% !important;
    height: 100vh !important;
    min-height: 100vh !important;
    background-color: #FFFFFF !important;
    margin: 0 auto !important;
    box-sizing: border-box !important;
    overflow: hidden !important;
    box-shadow:
        0 0 0 8px #1a1a2e,
        0 0 0 10px #2d2d44,
        0 25px 50px -12px rgba(0, 0, 0, 0.4),
        0 0 0 1px rgba(255,255,255,0.1) inset !important;
    border-radius: 44px !important;
    position: relative;
    display: flex !important;
    flex-direction: column !important;
}

/* ===== NOTCH / CAMERA CUTOUT (top) ===== */
[data-testid="stMain"] .block-container::before,
[data-testid="stMainBlockContainer"]::before {
    content: "";
    position: absolute;
    top: -10px;
    left: 50%;
    transform: translateX(-50%);
    width: 160px;
    height: 28px;
    background: #1a1a2e;
    border-radius: 0 0 18px 18px;
    z-index: 100;
    box-shadow: 0 2px 8px rgba(0,0,0,0.3);
}
[data-testid="stMain"] .block-container::after,
[data-testid="stMainBlockContainer"]::after {
    content: "";
    position: absolute;
    top: -4px;
    left: 50%;
    transform: translateX(-50%) translateX(-54px);
    width: 12px;
    height: 12px;
    background: #0d0d1a;
    border-radius: 50%;
    z-index: 101;
    box-shadow:
        72px 0 0 #0d0d1a,
        36px -3px 0 2px #0d0d1a;
}

/* ===== HOME INDICATOR BAR (bottom of phone frame) ===== */
[data-testid="stMain"] .block-container > div:first-child::before,
[data-testid="stMainBlockContainer"] > div:first-child::before {
    content: "";
    position: absolute;
    bottom: calc(4.5rem + env(safe-area-inset-bottom));
    left: 50%;
    transform: translateX(-50%);
    width: 134px;
    height: 5px;
    background: rgba(26, 26, 46, 0.35);
    border-radius: 3px;
    pointer-events: none;
    z-index: 50;
}

/* ===== CONTENT AREA (scrollable, flex:1) =====
   - flex:1 fills space between top and bottom
   - overflow-y:auto enables scrolling INSIDE phone frame
   - min-height:0 REQUIRED for flex child scrolling */
[data-testid="stMain"] .block-container > div:first-child {
    flex: 1 0 auto !important;
    overflow-y: auto !important;
    overflow-x: hidden !important;
    padding: 1.5rem 1.25rem calc(4.5rem + env(safe-area-inset-bottom)) !important;
    min-height: 0 !important;
    -webkit-overflow-scrolling: touch;
}

[data-testid="stMain"] .block-container * { box-sizing: border-box !important; }

/* ===== BUTTON STYLES ====='''

content = content.replace(old, new)

with open('shared/auth.py', 'w', encoding='utf-8') as f:
    f.write(content)

print('Updated!')