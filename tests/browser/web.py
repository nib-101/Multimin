import os,time
from cryptography.fernet import Fernet
os.environ.update(KEY=Fernet.generate_key().decode(),PASSWORD='synthetic-login')
import app
app.hosts["sample"]=dict(name="A <sample> \"quoted\"",address="server.example:10000",packages=[],status="Current",token="fixture",timestamp=int(time.time()))
@app.app.post('/fixture-age')
def age():
    app.g.session['verified']-=601
    return '',204
app.app.run(host='127.0.0.1',port=8080)
