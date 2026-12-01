# 终极纯数学引擎：不判断运动，不查字典，只负责算数
def calc_calories_engine(mets, duration_min, weight):
    # 兜底：如果大模型传了小时（如0.5），转成分钟
    if duration_min < 2:
        duration_min = duration_min * 60
        
    calories = mets * weight * (duration_min / 60)
    return f"【底层计算引擎】基于基础代谢当量(METs) {mets:.1f}，计算得出大约消耗 {calories:.0f} 大卡。"