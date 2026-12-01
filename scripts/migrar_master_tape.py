#!/usr/bin/env python3
"""
Migración Master Tape: lee data/OK_MASTER_TAPE_2025.xlsx y carga turnos + saldos en Firestore.

Uso:
    python3 scripts/migrar_master_tape.py --dry-run          # solo muestra, sin escribir
    python3 scripts/migrar_master_tape.py                      # escribe todo
    python3 scripts/migrar_master_tape.py --desde 2025-06-01 --hasta 2025-12-31
    python3 scripts/migrar_master_tape.py --solo-saldos       # solo sube saldos/feriados

Requisitos: requests (pip install requests) + firebase login activo
"""
import zipfile, xml.etree.ElementTree as ET, sys, json, re, time, argparse
import requests
from pathlib import Path
from datetime import date, timedelta
from collections import Counter

# ==================== CONFIG ====================
XLSX_PATH  = Path(__file__).parent.parent / 'data' / 'OK_MASTER_TAPE_2025.xlsx'
PROJECT_ID = 'operaciones-746b5'
FS_BASE    = f'https://firestore.googleapis.com/v1/projects/{PROJECT_ID}/databases/(default)/documents'
FIREBASE_CFG   = Path.home() / '.config' / 'configstore' / 'firebase-tools.json'
CLIENT_ID      = '563584335869-fgrhgmd47bqnekij5i8b5pr03ho849e6.apps.googleusercontent.com'
CLIENT_SECRET  = 'j9iVZfS8kkCEFUPaAeJV0sAi'

AREA = 'MASTER_TAPE'
NS   = {'s': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}

# Mapeo valor Excel → (tipo, hora_ini, hora_fin)
TIPO_MAP = {
    '06:00 a 14:00': ('M',     '06:00', '14:00'),
    '14:00 a 22:00': ('T',     '14:00', '22:00'),
    '22:00 a 06:00': ('N',     '22:00', '06:00'),
    '12:00 a 20:00': ('12-20', '12:00', '20:00'),
    'FCO':           ('FCO',   '',      ''),
    'FCO X':         ('FCOX',  '',      ''),
    'FCO A':         ('FCOA',  '',      ''),
    'FDO':           ('FDO',   '',      ''),
    'VAC':           ('VAC',   '',      ''),
    'ENF':           ('ENF',   '',      ''),
    'Lic Duelo':     ('LI',    '',      ''),
    'R':             ('R',     '',      ''),
}

# Operadores: nombre en XLSX, legajo, fila (1-indexed)
OPERADORES = [
    {'nombre_xlsx': 'DIEGO 2749',    'nombre': 'DIEGO',     'nombre_display': 'Diego',     'legajo': '2749',   'row': 9},
    {'nombre_xlsx': 'DANIEL 1022',   'nombre': 'DANIEL',    'nombre_display': 'Daniel',    'legajo': '1022',   'row': 12},
    {'nombre_xlsx': 'ALEJANDRO 2929','nombre': 'ALEJANDRO', 'nombre_display': 'Alejandro', 'legajo': '2929',   'row': 15},
    {'nombre_xlsx': 'MARCELO 1378',  'nombre': 'MARCELO',   'nombre_display': 'Marcelo',   'legajo': '1378',   'row': 18},
    {'nombre_xlsx': 'FEDERICO 2824', 'nombre': 'FEDERICO',  'nombre_display': 'Federico',  'legajo': '2824',   'row': 21},
    {'nombre_xlsx': 'RELEVO',        'nombre': 'RELEVO',    'nombre_display': 'Relevo',    'legajo': 'RELEVO', 'row': 24},
]

# Columnas de saldos en HORARIOS (col index → campo Firestore)
SALDO_COLS = {
    1:  'fco_x',
    2:  'feriados_trabajados',
    3:  'fco_ajuste',
    4:  'fco_pendientes',
    5:  'vac_2024',
    6:  'vac_2025',
    7:  'vac_2026',
    8:  'vac_pendientes',
    9:  'vac_ajuste',
    10: 'vac_tomadas',
    11: 'vac_restan',
}

# Fechas que requieren revisión (flag "x" en FERIADOS 2025)
FECHAS_REVISION = {'2025-11-21'}

# ==================== AUTENTICACIÓN ====================
_token = None
_token_exp = 0

def get_token():
    global _token, _token_exp
    if _token and time.time() < _token_exp - 60:
        return _token
    if not FIREBASE_CFG.exists():
        raise RuntimeError(
            f'No se encontró {FIREBASE_CFG}. '
            'Ejecutá: firebase login'
        )
    cfg = json.loads(FIREBASE_CFG.read_text())
    r = requests.post('https://oauth2.googleapis.com/token', data={
        'grant_type':    'refresh_token',
        'refresh_token': cfg['tokens']['refresh_token'],
        'client_id':     CLIENT_ID,
        'client_secret': CLIENT_SECRET,
    })
    r.raise_for_status()
    d = r.json()
    _token     = d['access_token']
    _token_exp = time.time() + int(d['expires_in'])
    return _token

def hdrs():
    return {'Authorization': f'Bearer {get_token()}', 'Content-Type': 'application/json'}

def to_fs_fields(doc_dict):
    """Convierte dict Python → fields Firestore REST."""
    fields = {}
    for k, v in doc_dict.items():
        if isinstance(v, bool):
            fields[k] = {'booleanValue': v}
        elif v is None:
            fields[k] = {'nullValue': None}
        elif isinstance(v, (int, float)):
            fields[k] = {'doubleValue': float(v)}
        else:
            fields[k] = {'stringValue': str(v)}
    return fields

def fs_patch(collection, doc_id, doc_dict):
    """Upsert de documento con ID conocido (PATCH = set sin merge)."""
    url = f'{FS_BASE}/{collection}/{doc_id}'
    r = requests.patch(url, json={'fields': to_fs_fields(doc_dict)}, headers=hdrs())
    r.raise_for_status()
    return r.json()

# ==================== LECTURA XLSX ====================
def load_xlsx():
    """Retorna dict {row_num: {col_idx: valor}} para hoja HORARIOS."""
    with zipfile.ZipFile(XLSX_PATH) as z:
        sst = ET.parse(z.open('xl/sharedStrings.xml')).getroot()
        strings = [
            ''.join(n.text or '' for n in si.iter('{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t'))
            for si in sst.findall('.//s:si', NS)
        ]
        ws = ET.parse(z.open('xl/worksheets/sheet1.xml')).getroot()

        def col_idx(ref):
            s = ''.join(c for c in ref if c.isalpha())
            n = 0
            for ch in s:
                n = n * 26 + (ord(ch) - 64)
            return n - 1

        def cell_val(c):
            v_el = c.find('s:v', NS)
            if v_el is None:
                return ''
            if c.get('t', '') == 's':
                return strings[int(v_el.text)]
            return v_el.text or ''

        rows = {}
        for row_el in ws.findall('.//s:row', NS):
            rn = int(row_el.get('r', '0'))
            d = {}
            for c in row_el.findall('s:c', NS):
                d[col_idx(c.get('r', 'A1'))] = cell_val(c)
            rows[rn] = d
    return rows

# ==================== PARSEO DE TURNOS ====================
def parse_horarios(rows, desde=None, hasta=None):
    """
    Retorna lista de dicts listo para subir a Firestore como doc en colección 'turnos'.
    Key especial 'doc_id' se usa como ID del documento (no se sube como campo).
    """
    hdr = rows.get(6, {})

    # Mapeo col_index → date
    date_cols = {}
    for ci, v in hdr.items():
        if ci < 12 or not v:
            continue
        try:
            d = date(1899, 12, 30) + timedelta(days=float(v))
            fecha_str = d.isoformat()
            if desde and fecha_str < desde:
                continue
            if hasta and fecha_str > hasta:
                continue
            date_cols[ci] = fecha_str
        except (ValueError, TypeError):
            pass

    registros = []
    for op in OPERADORES:
        row = rows.get(op['row'], {})
        for ci, fecha_str in date_cols.items():
            val_raw = row.get(ci, '')
            if isinstance(val_raw, str):
                val_raw = val_raw.strip()
            if not val_raw:
                continue

            tipo, hora_ini, hora_fin = TIPO_MAP.get(val_raw, (str(val_raw).upper()[:8], '', ''))
            requiere_revision = fecha_str in FECHAS_REVISION

            doc_id = f'MASTER_TAPE_{op["legajo"]}_{fecha_str}'
            registros.append({
                'doc_id':            doc_id,
                'fecha':             fecha_str,
                'area':              AREA,
                'legajo':            op['legajo'],
                'operador':          op['legajo'],
                'nombre':            op['nombre'],
                'tipo':              tipo,
                'planificado':       tipo,
                'hora_ini':          hora_ini,
                'hora_fin':          hora_fin,
                'ini':               hora_ini,
                'fin':               hora_fin,
                'origen':            'rotacion',
                'empresa_entrada':   '',
                'empresa_salida':    '',
                'estado':            '',
                'ausencia':          '',
                'nota':              '',
                'valor_original':    val_raw,
                'requiere_revision': requiere_revision,
                'created_by':        'migrar_master_tape.py',
            })

    return registros

# ==================== PARSEO DE SALDOS ====================
def parse_saldos(rows):
    """Retorna list de {doc_id, ...campos} para colección master_tape_config."""
    saldos = []
    for op in OPERADORES:
        row = rows.get(op['row'], {})
        doc = {'area': AREA}
        for ci, campo in SALDO_COLS.items():
            v = row.get(ci, '')
            try:
                v = float(v) if v not in ('', None) else ''
            except (ValueError, TypeError):
                pass
            doc[campo] = v if v != '' else None
        saldos.append({'doc_id': op['legajo'], **doc})
    return saldos

# ==================== FERIADOS ====================
def parse_feriados(rows):
    """
    Parsea fila 4 (FERIADO markers en HORARIOS) para identificar días feriados.
    Retorna dict {fecha_str: True} de columnas marcadas como feriado.
    """
    hdr_dates = {}
    hdr_row = rows.get(6, {})
    for ci, v in hdr_row.items():
        if ci < 12 and not v:
            continue
        try:
            d = date(1899, 12, 30) + timedelta(days=float(v))
            hdr_dates[ci] = d.isoformat()
        except (ValueError, TypeError):
            pass

    feriado_row = rows.get(4, {})
    feriados = {}
    for ci, v in feriado_row.items():
        if ci in hdr_dates and v and 'FERIADO' in str(v).upper():
            feriados[hdr_dates[ci]] = True

    return feriados

# ==================== MAIN ====================
def main():
    p = argparse.ArgumentParser(description='Migración Master Tape → Firestore')
    p.add_argument('--dry-run',      action='store_true', help='Solo muestra sin escribir')
    p.add_argument('--desde',        default='',          help='Fecha inicio yyyy-mm-dd')
    p.add_argument('--hasta',        default='',          help='Fecha fin yyyy-mm-dd')
    p.add_argument('--solo-saldos',  action='store_true', help='Solo sube saldos y config')
    p.add_argument('--solo-turnos',  action='store_true', help='Solo sube turnos')
    p.add_argument('--delay',        type=float, default=0.02, help='Delay entre escrituras (s)')
    args = p.parse_args()

    print(f'[Master Tape] XLSX: {XLSX_PATH}')
    if not XLSX_PATH.exists():
        print(f'[ERROR] No se encontró {XLSX_PATH}')
        sys.exit(1)

    rows = load_xlsx()
    print(f'[Master Tape] XLSX cargado OK.')

    hacer_turnos = not args.solo_saldos
    hacer_saldos = not args.solo_turnos

    # ---- TURNOS ----
    if hacer_turnos:
        registros = parse_horarios(rows, args.desde or None, args.hasta or None)
        tipos_cnt  = Counter(r['tipo'] for r in registros)
        rev_cnt    = sum(1 for r in registros if r['requiere_revision'])
        print(f'[Master Tape] Turnos a migrar: {len(registros)}')
        print(f'[Master Tape] Tipos: {dict(tipos_cnt.most_common())}')
        if rev_cnt:
            print(f'[Master Tape] ⚠  {rev_cnt} turno(s) con requiere_revision=True')

        if args.dry_run:
            print('\n[DRY RUN] Primeros 12 turnos:')
            for r in registros[:12]:
                print(f"  {r['doc_id']}: tipo={r['tipo']:6} {r['hora_ini']}-{r['hora_fin']}"
                      f"{' ⚠' if r['requiere_revision'] else ''}")
        else:
            try:
                get_token()
                print('[Master Tape] Token Firebase OK')
            except Exception as e:
                print(f'[ERROR] Token: {e}\n  → firebase login')
                sys.exit(1)

            ok = err = 0
            for i, r in enumerate(registros):
                doc_id = r.pop('doc_id')
                try:
                    fs_patch('turnos', doc_id, r)
                    ok += 1
                    if ok % 100 == 0:
                        print(f'  … {ok}/{len(registros)+err} turnos')
                except Exception as e:
                    err += 1
                    print(f'  [ERR] {doc_id}: {e}')
                if args.delay:
                    time.sleep(args.delay)
            print(f'[Master Tape] Turnos: OK={ok} ERR={err}')

    # ---- SALDOS ----
    if hacer_saldos:
        saldos = parse_saldos(rows)
        print(f'\n[Master Tape] Saldos a subir: {len(saldos)} operadores')

        if args.dry_run:
            for s in saldos:
                did = s.pop('doc_id','?')
                print(f"  {did}: vac2025={s.get('vac_2025')} vac_restan={s.get('vac_restan')} fco_pend={s.get('fco_pendientes')}")
        else:
            ok = err = 0
            for s in saldos:
                doc_id = s.pop('doc_id')
                try:
                    fs_patch('master_tape_config', doc_id, s)
                    ok += 1
                except Exception as e:
                    err += 1
                    print(f'  [ERR saldo] {doc_id}: {e}')
            print(f'[Master Tape] Saldos: OK={ok} ERR={err}')

    if args.dry_run:
        print('\n[DRY RUN] Fin. No se escribió nada en Firestore.')
    else:
        print('\n[Master Tape] Migración completa.')
        print('  → Revisá la grilla en /MasterTape.html')
        print('  → Turnos con requiere_revision=True: buscar en la grilla (borde rojo)')

if __name__ == '__main__':
    main()
