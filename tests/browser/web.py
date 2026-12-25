import os,time
from cryptography.fernet import Fernet
os.environ.update(KEY=Fernet.generate_key().decode(),PASSWORD='synthetic-login')
tls = os.getenv('TEST_TLS')=='1'
if tls:
    os.environ.update(SECURE_COOKIES='1',REMEMBER_DAYS='7',SESSION_IDLE_MINUTES='240',SESSION_MAX_HOURS='24')
import app
app.releases.fetch=lambda: "v0.1.0-beta.10"
app.releases.BUILD="image"
if tls:
    app.sessions.persist(dict(secret='JBSWY3DPEHPK3PXP',last=-1,recovery=[]))
app.hosts["sample"]=dict(name="A <sample> \"quoted\"",address="server.example:10000",packages=[],status="Current",token="fixture",timestamp=int(time.time()))
now=int(time.time())
app.hosts["sample"].update(reboot=True,transport='Native RPC',metrics=dict(checked=now,boot=now-183600,uptime=183600))
app.hosts["second"]=dict(name="B",address="second.example:10000",packages=[],status="Current",transport="Native RPC",token="second",timestamp=now,reboot=False,metrics=dict(checked=now-900,uptime=1234))
if tls:
    app.hosts['second']['dockerRecovery']=dict(id='job',names={'fixture':'web'},stage='Check Docker.',restore=True)
    app.maintenance.inspect_recovery=lambda *_:dict(rebooted=True,containers=[dict(name='web',status='Running')])
@app.app.post('/fixture-expire-enrollment')
def expire_enrollment():
    app.g.session['pending'] = (time.monotonic()-1,app.g.session['pending'][1])
    return '',204

@app.app.post('/fixture-age')
def age():
    app.g.session['verified']-=601
    return '',204
app.app.run(host='127.0.0.1',port=8080,ssl_context='adhoc' if tls else None)
