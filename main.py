# main.py
# 启动命令: uvicorn main:app --host 0.0.0.0 --port 8000
from fastapi import FastAPI, UploadFile, File
from fastapi.responses import JSONResponse
from scrm_skill import SCRMDataEngine
import shutil
import os

app = FastAPI(title="SCRM Funnel Strategy Skill API")

# 【核心重构】使用相对路径，确保在你的本地电脑上绝对安全
UPLOAD_DIR = "./scrm_uploads"
OUTPUT_DIR = "./scrm_outputs"

# 初始化引擎时，把你的本地输出目录传进去
engine = SCRMDataEngine(output_dir=OUTPUT_DIR) 

@app.post("/api/v1/run_scrm_funnel")
async def run_scrm_funnel(file1: UploadFile = File(...), file2: UploadFile = File(...)):
    """
    OpenClaw Agent 调用的接口
    """
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    
    path1 = os.path.join(UPLOAD_DIR, file1.filename)
    path2 = os.path.join(UPLOAD_DIR, file2.filename)
    
    # 接收 Agent 传过来的文件，保存在本地
    with open(path1, "wb") as buffer:
        shutil.copyfileobj(file1.file, buffer)
    with open(path2, "wb") as buffer:
        shutil.copyfileobj(file2.file, buffer)

    # 调用核心引擎 (把本地路径喂给它)
    result = engine.run_funnel([path1, path2])
    
    # 拔X无情：算完立刻删掉你同事传进来的原始表，保护数据隐私
    if os.path.exists(path1): os.remove(path1)
    if os.path.exists(path2): os.remove(path2)
    
    if result["status"] == "error":
        return JSONResponse(content={"error": result["message"]}, status_code=400)
        
    return JSONResponse(content={
        "markdown_report": result["report"], # Agent 会在对话框里直接朗读或打印这段文本
        "generated_files": result["files"]   # 生成的附件路径
    })