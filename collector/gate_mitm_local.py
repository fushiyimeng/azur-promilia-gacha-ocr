#!/usr/bin/env python3
import os, sys, socket, selectors, time, struct, json, hashlib, select, traceback
import pydivert
try: import lz4.block as _lz4block
except Exception: _lz4block=None
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives import hashes

BASE = os.path.dirname(os.path.abspath(__file__))
OUTDIR = os.environ.get('GACHA_NET_DIR') or BASE
try: os.makedirs(OUTDIR, exist_ok=True)
except OSError: pass
LOG = os.path.join(OUTDIR, 'local_mitm.log')
PLAIN = os.path.join(OUTDIR, 'local_mitm_plain.jsonl')
STATE = os.path.join(OUTDIR, 'local_mitm_state.json')
HISTORY_NTF = os.path.join(OUTDIR, 'history_ntf.jsonl')
STOPFILE = os.path.join(OUTDIR, 'local_mitm.stop')
OWN_PORT_LO = 40000
OWN_PORT_HI = 45000
FILTER = 'outbound and udp.DstPort == 2001 and (udp.SrcPort < %d or udp.SrcPort > %d)' % (OWN_PORT_LO, OWN_PORT_HI)
DOMAIN = b'manjuu/gate-handshake/v3'
INFO_C2S = b'manjuu/gate/v3/c2s'
INFO_S2C = b'manjuu/gate/v3/s2c'

X=[0x52,0x54,0x45,0x57,0x67,0x64,0x73,0x74,0x25,0x5E,0x26,0x32,0x33,0x66,0x62,0x38,0x37,0x2A,0x23,0x57,0x33,0x72,0x64,0x66,0x64,0x36,0x37,0x57,0x24,0x23,0x26,0x5E,0x2A,0x26,0x2A,0x40,0x23,0x21,0x24,0x44,0x46,0x65,0x64,0x66,0x74,0x79,0x24,0x5E,0x25,0x54,0x57,0x23,0x23,0x45,0x23,0x40,0x25,0x24,0x64,0x73,0x54,0x48,0x5E,0x2A,0x26,0x2A,0x26,0x66,0x61,0x73,0x64,0x66,0x61,0x3C,0x3E,0x3C,0x3F,0x3E,0x3E,0x4C,0x66,0x64,0x66,0x64,0x66,0x46,0x24,0x54,0x24,0x67,0x67,0x61,0x64,0x73,0x66,0x34,0x5E,0x26,0x6B,0x25,0x40,0x23,0x24,0x2A,0x29,0x23,0x21,0x46,0x47,0x46,0x44,0x47,0x73,0x24,0x23,0x25,0x25,0x26,0x25,0x44,0x47,0x46,0x65,0x61,0x77,0x65,0x66]

def log(msg):
    with open(LOG, 'a') as f:
        f.write(time.strftime('%H:%M:%S') + ' ' + str(msg) + '\n')

def xor_record(rec):
    b=bytearray(rec); L=len(b); idx=(L//3)%len(X)
    for o in range(7,L):
        b[o]^=X[idx]; idx=(idx+1)%len(X)
    return bytes(b)

def read_varint(b,i):
    v=0; s=0
    while i<len(b):
        c=b[i]; i+=1; v|=(c&0x7f)<<s
        if c<0x80: return v,i
        s+=7
    raise IndexError

def pb_fields(b):
    i=0; out=[]
    while i<len(b):
        try: key,i=read_varint(b,i)
        except IndexError: return out
        num=key>>3; wt=key&7
        if num==0: return out
        if wt==0:
            try: _,i=read_varint(b,i)
            except IndexError: return out
        elif wt==1: out.append((num,wt,i,8)); i+=8
        elif wt==2:
            try: n,i=read_varint(b,i)
            except IndexError: return out
            out.append((num,wt,i,n)); i+=n
        elif wt==5: out.append((num,wt,i,4)); i+=4
        else: return out
    return out

def pb_varint_field(b, target):
    i=0
    while i<len(b):
        try: key,i=read_varint(b,i)
        except Exception: return None
        fn=key>>3; wt=key&7
        if wt==0:
            v,i=read_varint(b,i)
            if fn==target: return v
        elif wt==1: i+=8
        elif wt==2:
            n,i=read_varint(b,i); i+=n
        elif wt==5: i+=4
        else: return None
    return None

def hkdf20(ikm, salt, info):
    return HKDF(algorithm=hashes.SHA256(), length=20, salt=salt, info=info).derive(ikm)

def transcript(cp, sp, domlen=None):
    t=bytearray(94)
    dl=len(DOMAIN) if domlen is None else domlen
    t[1]=dl; t[2:2+dl]=DOMAIN[:dl]; t[29]=3; t[30:62]=cp; t[62:94]=sp
    return bytes(t)

def derive_view(shared, cp, sp, domlen=None):
    salt=hashlib.sha256(transcript(cp,sp,domlen)).digest()
    c=hkdf20(shared,salt,INFO_C2S); s=hkdf20(shared,salt,INFO_S2C)
    return {'c2s': (c[:16], c[16:20]), 's2c': (s[:16], s[16:20]), 'salt': salt.hex(), 'domlen': domlen or len(DOMAIN)}

POOL_TO_TYPE={1001:1,1002:1,2001:2,2002:2,8001:8,9001:9,10001:10}

OUR_SERVER_PRIV = X25519PrivateKey.generate()
OUR_SERVER_PUB = OUR_SERVER_PRIV.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
OUR_CLIENT_PRIV = X25519PrivateKey.generate()
OUR_CLIENT_PUB = OUR_CLIENT_PRIV.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
log('KEYPAIRS our_server_pub=%s our_client_pub=%s' % (OUR_SERVER_PUB.hex(), OUR_CLIENT_PUB.hex()))

def new_ctx():
    return {'client_pub': None, 'server_pub': None, 'shared_c': None, 'shared_s': None,
            'server_keys': None, 'client_variants': None, 'active_client_idx': None}

def json_safe_ctx(ctx):
    out={'client_pub': ctx['client_pub'], 'server_pub': ctx['server_pub'], 'shared_c': ctx['shared_c'], 'shared_s': ctx['shared_s']}
    if ctx.get('server_keys'):
        out['server_keys']={'c2s':[ctx['server_keys']['c2s'][0].hex(),ctx['server_keys']['c2s'][1].hex()],'s2c':[ctx['server_keys']['s2c'][0].hex(),ctx['server_keys']['s2c'][1].hex()],'salt':ctx['server_keys']['salt']}
    if ctx.get('client_variants'):
        out['client_variants']=[{'c2s':[v['c2s'][0].hex(),v['c2s'][1].hex()],'s2c':[v['s2c'][0].hex(),v['s2c'][1].hex()],'salt':v['salt'],'domlen':v['domlen']} for v in ctx['client_variants']]
        out['active_client_idx']=ctx.get('active_client_idx')
    return out

def save_ctx_state(ctx):
    try:
        with open(STATE,'w') as f: json.dump(json_safe_ctx(ctx), f)
    except Exception as e: log('state save err %r'%e)

def logplain(dirn, rec, pt):
    obj={'t': round(time.time(),3), 'dir': dirn, 'id': (rec[5]<<8)|rec[6], 'flags': rec[4], 'err': (rec[7]<<8)|rec[8], 'len': len(rec), 'pt': pt.hex()}
    with open(PLAIN,'a') as f: f.write(json.dumps(obj)+'\n')

def process_record(ctx, dirn, rec):
    flags=rec[4]; mid=(rec[5]<<8)|rec[6]
    if flags & 4:
        seq=rec[25:33]; aad=rec[:33]; ct=rec[33:]
        if dirn=='IN':
            dv=ctx.get('server_keys')
            if not dv: log('NO SERVER KEYS for IN %d'%mid); return None
            key,pfx=dv['s2c']
            try: pt=AESGCM(key).decrypt(pfx+seq, ct, aad)
            except Exception as e:
                log('DEC FAIL IN id=%d len=%d %r'%(mid,len(rec),e)); return None
            hstat=None
            if mid==9706: hstat=collect_history(pt, rec[4])
            ci=ctx.get('active_client_idx') or 0
            cv=ctx['client_variants'][ci]
            k2,p2=cv['s2c']
            newct=AESGCM(k2).encrypt(p2+seq, pt, aad)
            logplain('IN', rec, pt)
            if mid==5011:
                pid=pb_varint_field(pt,2)
                if pid is not None: log('PLAYER player_id=%d UID=%d'%(pid,(3<<32)+pid))
            if mid==9705: log('HISTORY 9705 RSP err=%d ptlen=%d'%((rec[7]<<8)|rec[8],len(pt)))
            if hstat:
                q=ctx.get('hist_queue') or []
                inferred=hstat[4] if len(hstat)>4 else None
                if inferred is not None:
                    gt=inferred
                    if gt in q: q.remove(gt)
                else:
                    gt=q.pop(0) if q else ctx.get('hist_last_type')
                ctx['hist_queue']=q
                if hstat[2] and hstat[3]:
                    ctx.setdefault('auto_queue',[]).append({'type':gt,'cursor':hstat[3]})
                    log('HISTORY AUTO QUEUE type=%s cursor=%d'%(gt,hstat[3]))
            return rec[:33]+newct
        else:
            vs=ctx.get('client_variants')
            if not vs: log('NO CLIENT KEYS for OUT %d'%mid); return None
            ok=None
            for i,v in enumerate(vs):
                k,p=v['c2s']
                try: pt=AESGCM(k).decrypt(p+seq, ct, aad); ok=(i,v,pt); break
                except Exception: pass
            if ok is None: log('DEC FAIL OUT id=%d len=%d'%(mid,len(rec))); return None
            ctx['active_client_idx']=ok[0]; v=ok[1]; pt=ok[2]
            ctx['out_seq_last']=int.from_bytes(seq,'big')
            ctx['last_out_hdr']=rec[:33]
            if ctx.get('outn',0)<30:
                ctx['outn']=ctx.get('outn',0)+1; log('OUTDEC ok idx=%d id=%d'%(ok[0],mid))
            if mid==9705:
                gt=pb_varint_field(pt,1)
                ctx.setdefault('hist_queue',[]).append(gt)
                ctx['hist_last_type']=gt
                ctx['hist_req_hdr']=rec[:33]
                log('HISTORY REQ hdr=%s sn=%s'%(rec[:33].hex(),ctx.get('_cur_sn')))
                pt2=bump_select_num(pt)
                if pt2!=pt: log('HISTORY REQ type=%s select_num tuned'%gt)
                pt=pt2
            sk=ctx.get('server_keys')
            if not sk: log('NO SERVER KEYS for OUT %d'%mid); return None
            k2,p2=sk['c2s']
            newct=AESGCM(k2).encrypt(p2+seq, pt, aad)
            logplain('OUT', rec, pt)
            return rec[:33]+newct
    if dirn=='OUT' and mid==5001 and flags==0:
        dec=bytearray(xor_record(rec)); fs=pb_fields(dec[25:])
        for num,wt,fo,fl in fs:
            if num==43 and wt==2 and fl==32:
                orig=bytes(dec[25+fo:25+fo+32])
                if orig != OUR_CLIENT_PUB:
                    ctx['client_pub']=orig.hex(); ctx['server_pub']=None; ctx['server_keys']=None; ctx['client_variants']=None; ctx['active_client_idx']=None
                    ctx['shared_c']=OUR_SERVER_PRIV.exchange(X25519PublicKey.from_public_bytes(orig)).hex()
                    dec[25+fo:25+fo+32]=OUR_CLIENT_PUB
                    log('PATCHED CSEnterGame orig_client_pub=%s -> %s'%(orig.hex(),OUR_CLIENT_PUB.hex()))
                    save_ctx_state(ctx); return xor_record(dec)
                return None
        return None
    if dirn=='IN' and mid==5014 and flags==0:
        dec=bytearray(xor_record(rec)); fs=pb_fields(dec[25:])
        for num,wt,fo,fl in fs:
            if num==7 and wt==2 and fl==32:
                orig=bytes(dec[25+fo:25+fo+32])
                if orig != OUR_SERVER_PUB:
                    ctx['server_pub']=orig.hex()
                    ctx['shared_s']=OUR_CLIENT_PRIV.exchange(X25519PublicKey.from_public_bytes(orig)).hex()
                    dec[25+fo:25+fo+32]=OUR_SERVER_PUB
                    if ctx.get('client_pub'):
                        sc=bytes.fromhex(ctx['shared_c']); ss=bytes.fromhex(ctx['shared_s'])
                        ctx['server_keys']=derive_view(ss, OUR_CLIENT_PUB, orig)
                        ctx['client_variants']=[derive_view(sc, bytes.fromhex(ctx['client_pub']), OUR_SERVER_PUB, 24), derive_view(sc, bytes.fromhex(ctx['client_pub']), OUR_SERVER_PUB, 22)]
                        ctx['active_client_idx']=None
                        ctx['derived_at']=time.time(); ctx['auto_seeded']=False
                        log('DERIVED keys: server_salt=%s client_salts=%s'%(ctx['server_keys']['salt'], [v['salt'] for v in ctx['client_variants']]))
                    log('PATCHED SCEnterGameToken orig_server_pub=%s -> %s'%(orig.hex(),OUR_SERVER_PUB.hex()))
                    save_ctx_state(ctx); return xor_record(dec)
                return None
        return None
    return None

class DirReasm:
    def __init__(self, dirn, sendfn, ctx):
        self.dirn=dirn; self.sendfn=sendfn; self.ctx=ctx
        self.st={}; self.pending=[]
    def _st(self,conv):
        s=self.st.get(conv)
        if s is None:
            s={'next':None,'avail':{},'hold':{},'stream':bytearray(),'rp':0,'done':0,'sn_out':{},'sn_len':{},'sn_off':{}}; s['conv']=conv; log('NEW CONV %x'%conv)
            self.st[conv]=s
        return s
    def feed(self, data):
        dg={'raw':bytearray(data),'refs':[]}
        o=0 if self.dirn=='IN' else 8
        dbg=[]
        while o+24<=len(data):
            conv,cmd,frg,wnd,ts2,sn,una,ln=struct.unpack_from('<IBBHIIII',data,o)
            if cmd not in (81,82,83,84) or o+24+ln>len(data): break
            if cmd==81:
                dbg.append('%x:%d:%d:%d'%(conv,sn,frg,ln))
                ps=o+24; ref={'conv':conv,'sn':sn,'ps':ps,'pl':ln,'done':False,'payload':None}
                dg['refs'].append(ref); s=self._st(conv)
                s['last_una']=una; s['last_wnd']=wnd
                if sn in s['sn_out']:
                    ref['done']=True; ref['payload']=s['sn_out'][sn]
                else:
                    if sn not in s['avail']:
                        s['avail'][sn]=bytes(data[ps:ps+ln]); s['sn_len'][sn]=ln
                    s['hold'].setdefault(sn,[]).append(ref)
            o+=24+ln
        if self.dirn=='OUT' and getattr(self,'fdcount',0)<300:
            self.fdcount=getattr(self,'fdcount',0)+1
            log('OUTDG len=%d %s'%(len(data),','.join(dbg[:12])))
        if not dg['refs']:
            self.sendfn(bytes(data)); return
        self.pending.append(dg)
        self._advance(); self._flush()
    def _advance(self):
        for conv,s in self.st.items():
            if s['next'] is None and s['avail']: s['next']=min(s['avail'])
            while s['next'] is not None and s['next'] in s['avail']:
                sn=s['next']; p=s['avail'].pop(sn)
                s['sn_off'][sn]=len(s['stream']); s['stream']+=p; s['next']=sn+1
            self._process_records(s)
            if False:  # auto request now appended to client's outgoing push in _flush
                self._try_auto(s)
            if s['avail'] and (s['next'] not in s['avail']):
                if s.get('gapwarn',0)<20:
                    s['gapwarn']=s.get('gapwarn',0)+1
                    log('GAP %s conv=%x next=%s availn=%d minavail=%s'%(self.dirn,conv,s['next'],len(s['avail']),min(s['avail'])))
            for sn,off in list(s['sn_off'].items()):
                if sn in s['sn_out']: continue
                ln=s['sn_len'][sn]
                if off+ln <= s['done']:
                    pl=bytes(s['stream'][off:off+ln]); s['sn_out'][sn]=pl
                    for r in s['hold'].pop(sn,[]): r['done']=True; r['payload']=pl
                    del s['sn_off'][sn]
    def _try_auto(self, s):
        ctx=self.ctx
        q=ctx.get('auto_queue')
        if not q: return
        if s.get('next') is None: return
        if s.get('next') <= ctx.get('inj_until', -1): return
        fl=ctx.get('_flow')
        if not fl: return
        p=q[0]; gt=p.get('type'); cur=p.get('cursor')
        if gt is None: log('AUTO no type'); q.pop(0); return
        try: sel=int(open(os.path.join(BASE,'select_num.txt')).read().strip())
        except Exception: sel=20
        if not (0<sel<128): sel=20
        pt=b'\x08'+enc_varint(gt)+b'\x10'+enc_varint(cur)+b'\x18'+enc_varint(sel)
        hdr=bytearray(ctx.get('hist_req_hdr') or (b'\x00'*33))
        hdr[5:7]=struct.pack('>H',9705)
        n=33+len(pt)+16
        hdr[0:4]=struct.pack('>I',n)
        sq=int.from_bytes(hdr[9:13],'big'); hdr[9:13]=struct.pack('>I',(sq+1)&0xffffffff)
        gseq=(ctx.get('out_seq_last',0)+2)&0xffffffffffffffff
        hdr[25:33]=struct.pack('>Q',gseq)
        sk=ctx.get('server_keys')
        if not sk: return
        k2,p2=sk['c2s']
        ct=AESGCM(k2).encrypt(p2+struct.pack('>Q',gseq), pt, bytes(hdr))
        rec=bytes(hdr)+ct
        sn=s['next']+1
        wnd=s.get('last_wnd',128); una=s.get('last_una',0); ts=int(time.time()*1000)&0xffffffff
        seg=struct.pack('<IBBHIIII', s['conv'],81,0,wnd,ts,sn,una,len(rec))+rec
        fl['sock'].sendto(seg, fl['gate'])
        ctx['inj_until']=sn
        q.pop(0)
        log('AUTO HIST REQ sent: type=%s cursor=%d sn=%d (next=%d) gseq=%d rec_len=%d'%(gt,cur,sn,s['next'],gseq,len(rec)))
    def _process_records(self,s):
        st=s['stream']; rp=s['rp']
        while rp+4<=len(st):
            n=int.from_bytes(st[rp:rp+4],'big')
            if n<25 or n>20000000:
                log('BAD RECORD LEN at %d: %d'%(rp,n)); break
            if rp+n>len(st): break
            rec=bytes(st[rp:rp+n])
            self.ctx['_cur_sn']=None
            for _sn,_off in s['sn_off'].items():
                if _off<=rp<_off+s['sn_len'].get(_sn,0): self.ctx['_cur_sn']=_sn; break
            try: nr=process_record(self.ctx, self.dirn, rec)
            except Exception as e: log('process_record err %r'%e); nr=None
            if nr is not None and len(nr)==n: st[rp:rp+n]=nr
            rp+=n
        s['rp']=rp; s['done']=rp
    def _append_auto(self, dg, r):
        ctx=self.ctx
        q=ctx.get('auto_queue') or []
        if not q: return False
        if r['conv']==1: return False
        if r['ps']+r['pl'] != len(dg['raw']): return False
        oldlen=struct.unpack_from('<I', dg['raw'], r['ps']-4)[0]
        if oldlen != r['pl']: return False
        used=ctx.setdefault('auto_used_sns',[])
        snkey='%s:%s'%(r.get('conv'), r.get('sn'))
        if snkey in used: return False
        p=q[0]; gt=p.get('type'); cur=p.get('cursor')
        if gt is None: q.pop(0); return False
        try: sel=int(open(os.path.join(BASE,'select_num.txt')).read().strip())
        except Exception: sel=20
        if not (0<sel<128): sel=20
        pt=b'\x08'+enc_varint(gt)+b'\x10'+enc_varint(cur)+b'\x18'+enc_varint(sel)
        hdr=bytearray(ctx.get('hist_req_hdr') or (b'\x00'*33))
        hdr[5:7]=struct.pack('>H',9705)
        n=33+len(pt)+16
        hdr[0:4]=struct.pack('>I',n)
        # use a unique request-seq for the synthesized request so it cannot collide with the client's next real request seq (e.g. type10 req)
        hdr[9:13]=struct.pack('>I', 0x7E000000 | (int(time.time()*1000) & 0x00ffffff))
        gseq=(ctx.get('out_seq_last',0)+1)&0xffffffffffffffff
        hdr[25:33]=struct.pack('>Q',gseq)
        sk=ctx.get('server_keys')
        if not sk: return False
        k2,p2=sk['c2s']
        ct=AESGCM(k2).encrypt(p2+struct.pack('>Q',gseq), pt, bytes(hdr))
        rec=bytes(hdr)+ct
        struct.pack_into('<I', dg['raw'], r['ps']-4, oldlen+len(rec))
        dg['raw'].extend(rec)
        used.append(snkey)
        q.pop(0)
        log('AUTO HIST APPEND: type=%s cursor=%d via sn=%s dglen=%d->%d gseq=%d rec_len=%d'%(gt,cur,r.get('sn'),len(dg['raw'])-len(rec),len(dg['raw']),gseq,len(rec)))
        return True

    def _flush(self):
        if self.dirn=='OUT' and self.ctx.get('derived_at') and not self.ctx.get('auto_seeded') and time.time()-self.ctx['derived_at']>=10.0:
            c=self.ctx
            if c.get('last_out_hdr'):
                c['auto_queue']=(c.get('auto_queue') or [])+[{'type':t,'cursor':0} for t in (1,2,8,9,10)]
                c['hist_queue']=(c.get('hist_queue') or [])+[1,2,8,9,10]
                c['hist_req_hdr']=c.get('hist_req_hdr') or c['last_out_hdr']
                c['auto_seeded']=True
                log('AUTO SEED: enqueue 5 gacha_types (%.1fs after DERIVED)'%(time.time()-c['derived_at']))
        rest=[]; did=False
        for dg in self.pending:
            if all(r['done'] for r in dg['refs']):
                for r in dg['refs']: dg['raw'][r['ps']:r['ps']+r['pl']]=r['payload']
                if self.dirn=='OUT' and self.ctx.get('auto_queue') and not did:
                    try:
                        if self._append_auto(dg, dg['refs'][-1]): did=True
                    except Exception: log('append ERR '+traceback.format_exc().replace('\n',' | '))
                self.sendfn(bytes(dg['raw']))
            else: rest.append(dg)
        self.pending=rest


# ===== local WinDivert engine =====
_IPID=[0]

def _iph_chk(h):
    if len(h)%2: h=h+b'\0'
    s=0
    for i in range(0,len(h),2): s+=(h[i]<<8)|h[i+1]
    while s>>16: s=(s&0xffff)+(s>>16)
    return (~s)&0xffff

def make_udp_packet(src_ip,sport,dst_ip,dport,payload):
    total=20+8+len(payload)
    _IPID[0]=(_IPID[0]+1)&0xffff
    iph=bytearray(struct.pack('!BBHHHBBH4s4s',0x45,0,total,_IPID[0],0x4000,64,17,0,socket.inet_aton(src_ip),socket.inet_aton(dst_ip)))
    ck=_iph_chk(bytes(iph)); iph[10]=(ck>>8)&255; iph[11]=ck&255
    uh=bytearray(struct.pack('!HHHH',sport,dport,8+len(payload),0))
    pseudo=socket.inet_aton(src_ip)+socket.inet_aton(dst_ip)+struct.pack('!BBH',0,17,8+len(payload))
    uc=_iph_chk(pseudo+bytes(uh)+payload)
    if uc==0: uc=0xffff
    uh[6]=(uc>>8)&255; uh[7]=uc&255
    return bytes(iph)+bytes(uh)+payload

def _wire_top(b):
    i=0; out=[]
    while i<len(b):
        try: key,i=read_varint(b,i)
        except Exception: break
        fn=key>>3; wt=key&7
        if wt==0:
            v,i=read_varint(b,i); out.append((fn,0,v))
        elif wt==1: out.append((fn,1,b[i:i+8])); i+=8
        elif wt==2:
            n,i=read_varint(b,i); out.append((fn,2,b[i:i+n])); i+=n
        elif wt==5: out.append((fn,5,b[i:i+4])); i+=4
        else: break
    return out

def _hist_select():
    try: return int(open(os.path.join(BASE,'select_num.txt')).read().strip())
    except Exception: return 20

def enc_varint(v):
    out=bytearray()
    while True:
        b=v&0x7f; v>>=7
        if v: out.append(b|0x80)
        else: out.append(b); break
    return bytes(out)

def bump_select_num(pt):
    i=0
    while i<len(pt):
        try: key,i=read_varint(pt,i)
        except Exception: return pt
        fn=key>>3; wt=key&7
        if wt==0:
            vs=i; v,i=read_varint(pt,i)
            if fn==3 and (i-vs)==1:
                tv=_hist_select()
                if 0<tv<128 and tv!=v:
                    b=bytearray(pt); b[vs]=tv; return bytes(b)
        elif wt==1: i+=8
        elif wt==2:
            n,i=read_varint(pt,i); i+=n
        elif wt==5: i+=4
        else: return pt
    return pt

def collect_history(pt, flags=4):
    raw=pt
    if flags & 1:
        try: raw=_lz4block.decompress(pt, uncompressed_size=4*1024*1024)
        except Exception as e: log('HIST LZ4 FAIL %r'%e); return None
    fs=_wire_top(raw); nitems=0; total=0; more=0; nxt=0; gtype=None
    for fn,wt,v in fs:
        if fn==1 and wt==2:
            nitems+=1
            if gtype is None:
                for f2,w2,v2 in _wire_top(v):
                    if f2==3 and w2==0:
                        gtype=POOL_TO_TYPE.get(v2); break
        elif fn==2 and wt==0: total=v
        elif fn==3 and wt==0: nxt=v
        elif fn==4 and wt==0: more=v
    rec={'t':round(time.time(),3),'items':nitems,'total_count':total,'next_cursor':nxt,'has_more':more,'flags':flags,'gacha_type':gtype,'pt':raw.hex()}
    with open(HISTORY_NTF,'a') as fh: fh.write(json.dumps(rec)+'\n')
    log('HISTORY NTF items=%d total=%d has_more=%d next=%d gtype=%s'%(nitems,total,more,nxt,gtype))
    return (nitems,total,more,nxt,gtype)

W=None
flows={}
sock_to_flow={}
own_ports=set()
socklist=[]

def inject_to_client(fl,data):
    raw=make_udp_packet(fl['gate'][0],fl['gate'][1],fl['client'][0],fl['client'][1],data)
    pkt=pydivert.Packet(raw,direction=pydivert.Direction.OUTBOUND)
    W.send(pkt)
    fl['inj']=fl.get('inj',0)+1
    if fl['inj']<=3 or fl['inj']%500==0: log('INJECT to client %s:%d len=%d count=%d'%(fl['client'][0],fl['client'][1],len(data),fl['inj']))

def make_flow(src_ip,sp,dst_ip,dp):
    s=None
    for port in range(OWN_PORT_LO,OWN_PORT_HI):
        if port in own_ports: continue
        try:
            s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM); s.bind(('0.0.0.0',port)); break
        except OSError:
            if s: s.close(); s=None; continue
    if s is None: raise RuntimeError('no own port available')
    s.setblocking(False)
    try: s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4*1024*1024)
    except OSError: pass
    fl={'client':(src_ip,sp),'gate':(dst_ip,dp),'ctx':new_ctx(),'sock':s,'inj':0}
    fl['ctx']['_flow']=fl
    sock_to_flow[s]=fl; socklist.append(s); own_ports.add(port); flows[(src_ip,sp)]=fl
    fl['outr']=DirReasm('OUT', lambda b,fl=fl: fl['sock'].sendto(b,fl['gate']), fl['ctx'])
    fl['inr']=DirReasm('IN', lambda b,fl=fl: inject_to_client(fl,b), fl['ctx'])
    log('NEW FLOW client %s:%d -> gate %s:%d ownport %d'%(src_ip,sp,dst_ip,dp,port))
    return fl

def handle_out(p):
    if p.src_port in own_ports:
        W.send(p); return
    key=(p.src_addr,p.src_port)
    fl=flows.get(key)
    if fl is None:
        fl=make_flow(p.src_addr,p.src_port,p.dst_addr,p.dst_port)
    elif fl['gate']!=(p.dst_addr,p.dst_port):
        log('WARN gate changed %r -> %r'%(fl['gate'],(p.dst_addr,p.dst_port)))
        fl['gate']=(p.dst_addr,p.dst_port)
    fl['outr'].feed(bytes(p.payload))

def main():
    global W
    try: os.remove(STOPFILE)
    except OSError: pass
    w=pydivert.WinDivert(FILTER)
    w.open()
    W=w
    try: open(os.path.join(OUTDIR,'local_mitm.pid'),'w').write(str(os.getpid()))
    except OSError: pass
    log('LOCAL MITM READY filter='+FILTER)
    print('LOCAL MITM READY', flush=True)
    try:
        while True:
            if os.path.exists(STOPFILE):
                log('STOP file seen'); break
            try: p=w.recv(timeout=0.005)
            except TimeoutError: p=None
            except Exception as e:
                log('RECV ERR %r'%e); break
            if p is not None:
                try: handle_out(p)
                except Exception: log('handle_out ERR '+traceback.format_exc().replace('\n',' | '))
            if socklist:
                while True:
                    try: rr,_,_=select.select(socklist,[],[],0)
                    except OSError: rr=[]; break
                    if not rr: break
                    for sc in rr:
                        while True:
                            try: data=sc.recvfrom(65535)[0]
                            except BlockingIOError: break
                            except OSError: break
                            fl=sock_to_flow.get(sc)
                            if fl:
                                try: fl['inr'].feed(data)
                                except Exception: log('feed_in ERR '+traceback.format_exc().replace('\n',' | '))
    finally:
        try: w.close()
        except Exception: pass
        log('LOCAL MITM STOPPED')

if __name__=='__main__':
    try:
        main()
    except Exception:
        with open(os.path.join(BASE,'local_mitm_error.log'),'a') as fh: fh.write(time.strftime('%H:%M:%S ') + traceback.format_exc() + '\n')
        raise