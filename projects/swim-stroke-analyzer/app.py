from flask import Flask, send_from_directory, jsonify
app=Flask(__name__,static_folder="static")
@app.route("/")
def home(): return send_from_directory(".","index.html")
@app.route("/health")
def health(): return jsonify(ok=True,project="Swim Stroke Analyzer",port=5009)
if __name__=="__main__": app.run(host="127.0.0.1",port=5009)
