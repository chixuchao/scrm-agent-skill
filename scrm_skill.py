# scrm_skill.py
import pandas as pd
import numpy as np
import random
import os

class SCRMDataEngine:
    def __init__(self, output_dir="./scrm_outputs"):
        """
        初始化引擎，指定结果输出目录
        """
        self.output_dir = os.path.abspath(output_dir)
        os.makedirs(self.output_dir, exist_ok=True)

    def run_funnel(self, file_paths: list):
        """
        执行核心漏斗计算
        :param file_paths: [企微客户列表路径, BI系统数据路径]
        """
        try:
            # ==========================================
            # 1. 读取数据 (替换了原来写死的 Google Drive 路径)
            # ==========================================
            file_wecom = file_paths[0]
            file_bi = file_paths[1]
            
            try:
                df_wecom = pd.read_excel(file_wecom, skiprows=3) # 表1 (企微)
                df_bi = pd.read_excel(file_bi)                   # 表2 (BI)
            except Exception as e:
                return {"status": "error", "message": f"文件读取失败，请确保上传的是正确的Excel格式。详情：{str(e)}"}

            store_name = df_bi['门店'].mode()[0] if '门店' in df_bi.columns else "未知门店"

            # 基础清洗
            df_bi.columns = df_bi.columns.str.strip()
            df_wecom.columns = df_wecom.columns.str.strip()
            if '会员号' in df_bi.columns:
                df_bi['会员号'] = df_bi['会员号'].astype(str).str.replace(r'\.0$', '', regex=True).str.strip()

            total_bi_count = len(df_bi)

            # ==========================================
            # 【过程1】：匹配合并与独立漏斗排查
            # ==========================================
            df_wecom['匹配会员号'] = np.nan
            if '客户名称' in df_wecom.columns:
                df_wecom['匹配会员号'] = df_wecom['客户名称'].astype(str).str.extract(r'(?<!\d)(\d{7,8})(?!\d)', expand=False)
            if '描述' in df_wecom.columns:
                id_from_desc = df_wecom['描述'].astype(str).str.extract(r'(?<!\d)(\d{7,8})(?!\d)', expand=False)
                df_wecom['匹配会员号'] = df_wecom['匹配会员号'].fillna(id_from_desc)

            df_wecom_valid = df_wecom.dropna(subset=['匹配会员号']).drop_duplicates(subset=['匹配会员号'])

            # 生成表3
            df_table3 = pd.merge(df_bi, df_wecom_valid, left_on='会员号', right_on='匹配会员号', how='left')

            # 门槛：是否为企微会员
            mask_wecom = df_table3['匹配会员号'].notna()
            matched_wecom_count = mask_wecom.sum()

            # 输出表3 (替换至本地目录)
            file_table3 = os.path.join(self.output_dir, f"{store_name}-已补充企微账号.csv")
            df_table3.drop(columns=['匹配会员号'], inplace=True, errors='ignore')
            df_table3.to_csv(file_table3, index=False, encoding='utf-8-sig')

            # 业务条件漏斗
            if '已购买品项' in df_table3.columns:
                mask_c1 = mask_wecom & df_table3['已购买品项'].fillna('').astype(str).str.contains('S10', case=False)
            else:
                mask_c1 = pd.Series(False, index=df_table3.index)

            if '活跃等级' in df_table3.columns:
                mask_c2 = mask_wecom & df_table3['活跃等级'].fillna('').astype(str).str.strip().isin(['沉睡', '休眠', '其他'])
            else:
                mask_c2 = pd.Series(False, index=df_table3.index)

            if '剩余品项' in df_table3.columns:
                s_left = df_table3['剩余品项'].fillna('').astype(str).str.strip().str.lower()
                mask_c3 = mask_wecom & ((s_left == '') | (s_left == 'nan') | (s_left == '0'))
            else:
                mask_c3 = pd.Series(False, index=df_table3.index)

            # 【靶向池】
            mask_all = mask_c1 & mask_c2 & mask_c3
            target_pool_count = mask_all.sum()

            # ==========================================
            # 【过程2】：策略贴标、隔离损失与下发
            # ==========================================
            df_table3['性别'] = df_table3['性别'].astype(str).str.strip()
            df_table3['年龄'] = pd.to_numeric(df_table3['年龄'], errors='coerce')

            mask_pop = mask_wecom & df_table3['性别'].isin(['男', '女']) & (df_table3['年龄'] >= 10) & (df_table3['年龄'] <= 100)
            valid_levels = ['S', 'A', 'B', 'C', 'D', 'E']

            df_for_tagging = df_table3.copy()
            df_for_tagging.insert(0, '策略标签', np.nan)
            df_for_tagging.insert(0, '策略序号', np.nan)
            random.seed(42)

            def apply_ab_strategy(row):
                if not (mask_all.get(row.name, False) and mask_pop.get(row.name, False)):
                    return (np.nan, np.nan)

                level, gender, age = str(row.get('客户等级', '')).strip().upper(), row.get('性别', ''), row.get('年龄', 0)
                if level in ['S', 'A']:
                    if gender == '女': return (1, random.choice(["S10高女45内A", "S10高女45内B"])) if age <= 45 else (2, random.choice(["S10高女45上A", "S10高女45上B"]))
                    elif gender == '男': return (3, random.choice(["S10高男45内A", "S10高男45内B"])) if age <= 45 else (4, random.choice(["S10高男45上A", "S10高男45上B"]))
                elif level in ['B', 'C', 'D', 'E']:
                    return (5, random.choice(["S10低女A", "S10低女B"])) if gender == '女' else (6, random.choice(["S10低男A", "S10低男B"]))
                return (np.nan, np.nan)

            if not df_for_tagging.empty:
                res = df_for_tagging.apply(apply_ab_strategy, axis=1, result_type='expand')
                df_for_tagging['策略序号'] = res[0]
                df_for_tagging['策略标签'] = res[1]

            # 表4生成
            df_table4 = df_for_tagging[df_for_tagging['策略标签'].notna()].copy()
            tagged_count = len(df_table4)

            tech_cols = ['策略标签', '会员号', '剩余品项', '客户名称', '添加人', '添加人账号']
            available_tech_cols = [c for c in tech_cols if c in df_table4.columns]

            # 输出表4 (替换至本地目录)
            file_table4 = os.path.join(self.output_dir, f"{store_name}-标签下发.csv")
            df_table4[available_tech_cols].to_csv(file_table4, index=False, encoding='utf-8-sig')

            # 表5生成 (损失表)
            df_loss = df_for_tagging[mask_all & df_for_tagging['策略标签'].isna()].copy()
            df_loss.drop(columns=['策略序号', '策略标签'], inplace=True, errors='ignore')
            loss_count = len(df_loss)

            loss_due_to_level = 0
            loss_due_to_demo = 0
            if loss_count > 0:
                loss_due_to_level = df_loss[~df_loss['客户等级'].astype(str).str.strip().str.upper().isin(valid_levels)].shape[0]
                loss_due_to_demo = loss_count - loss_due_to_level

            # 输出表5 (替换至本地目录)
            file_table5 = os.path.join(self.output_dir, f"{store_name}-打标签损失.csv")
            df_loss.to_csv(file_table5, index=False, encoding='utf-8-sig')

            # ==========================================
            # 2. 强视觉预警触发器与比例计算
            # ==========================================
            alert_bi_count = " ⚠️⚠️⚠️ [提示：你提供的会员数过少，建议检查是否下载全部会员数据] " if total_bi_count < 1000 else ""

            if matched_wecom_count == 0:
                alert_wecom_count = " ⚠️⚠️⚠️ [提示：员工企微没有下载到] "
            elif 0 < matched_wecom_count < 500:
                alert_wecom_count = " ⚠️⚠️⚠️ [提示：企微备注中含会员号数量较少] "
            else:
                alert_wecom_count = ""

            alert_tagged = " ⚠️⚠️⚠️ [提示：检查年龄和性别字段，是否全为空值] " if tagged_count == 0 else ""

            pct_matched = f"{matched_wecom_count/total_bi_count:.2%}" if total_bi_count > 0 else "0.00%"
            pct_target = f"{target_pool_count/total_bi_count:.2%}" if total_bi_count > 0 else "0.00%"
            pct_tagged = f"{tagged_count/total_bi_count:.2%}" if total_bi_count > 0 else "0.00%"

            # ==========================================
            # 3. 组装 Markdown 报告 (由 Agent 直接在对话框展示)
            # ==========================================
            report = f"""
### 📊 【全局漏斗概览：{store_name}】

| 漏斗阶段指标 | 绝对人数 | 全局占比 (转化率) |
| :--- | :--- | :--- |
| **总会员数** | {total_bi_count} 人 | 100% |
| **能匹配到企微的会员数** | {matched_wecom_count} 人 | {pct_matched} |
| **同时满足业务条件1、2、3** | {target_pool_count} 人 | {pct_target} |
| **成功打上策略标签的会员数** | {tagged_count} 人 | {pct_tagged} |

#### 🔍 诊断明细与预警
- **数据源检验**：BI会员 {total_bi_count} 人 {alert_bi_count} | 企微匹配成功 {matched_wecom_count} 人 {alert_wecom_count}
- **漏斗拆解**：做过S10项目 ({mask_c1.sum()}人) ➡️ 沉睡/休眠/其他 ({mask_c2.sum()}人) ➡️ 剩余品项为0 ({mask_c3.sum()}人)
- **策略分配结果**：共打标 {tagged_count} 人 {alert_tagged}
"""
            # 附加策略标签分布
            if tagged_count > 0:
                dist = df_table4.groupby(['策略标签']).size().reset_index(name='人数')
                report += "\n**标签分布明细：**\n"
                for _, r in dist.iterrows():
                    report += f"- {r['策略标签']}: {r['人数']} 人\n"

            report += f"""
#### 📉 损失盘点
- **打标签环节总损失**：{loss_count} 人
- **损失原因诊断**：客户等级异常丢弃 {loss_due_to_level} 人，年龄/性别异常筛掉 {loss_due_to_demo} 人。
"""
            # ==========================================
            # 4. 封装并返回结果
            # ==========================================
            return {
                "status": "success",
                "report": report,
                "files": [file_table3, file_table4, file_table5]
            }

        except Exception as e:
            return {"status": "error", "message": str(e)}