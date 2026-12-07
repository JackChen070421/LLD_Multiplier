# -*- coding: utf-8 -*-
"""Research-only growth reference; not a validated clinical predictor.
Dependencies: numpy scipy artifact_tool. Run: python build_global_growth.py
All source nodes transcribed from supplied Excel and Li 2016 / Paley 2000.
Optional previous CSV in same directory enables old-version comparisons.
"""
import os
os.environ.setdefault('OPENBLAS_NUM_THREADS','1')
os.environ.setdefault('OMP_NUM_THREADS','1')
import csv, math, pathlib
import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.optimize import minimize, LinearConstraint, Bounds, linprog
from scipy.linalg import qr
from scipy.special import comb
from artifact_tool import Workbook, SpreadsheetFile
OUT=pathlib.Path(__file__).resolve().parent
HA=np.array([0,.25,.5,.75,1,2,3,4,5,6,7,8])
H={'男':np.array([16.8,21,24.1,26.4,28.5,34.9,39.7,44.2,48.3,52.1,55.8,59.5]),'女':np.array([16.5,20.5,23.6,25.8,28,34.5,39.3,44,48.1,51.8,55.3,58.8])}
HM={'男':79.8,'女':73.2}
CA=np.arange(8,18.01,.5)
C={'男':np.array([[1.397,1.390,1.394],[1.358,1.339,1.349],[1.320,1.292,1.306],[1.279,1.252,1.266],[1.242,1.220,1.231],[1.208,1.189,1.199],[1.177,1.162,1.170],[1.151,1.139,1.145],[1.124,1.114,1.119],[1.100,1.089,1.095],[1.074,1.067,1.071],[1.049,1.049,1.049],[1.031,1.032,1.032],[1.017,1.021,1.019],[1.006,1.013,1.010],[1.003,1.009,1.006],[1.002,1.005,1.004],[1.001,1.002,1.002],[1,1.002,1.001],[1,1,1],[1,1,1]]),'女':np.array([[1.310,1.311,1.311],[1.267,1.262,1.265],[1.226,1.216,1.221],[1.189,1.175,1.182],[1.153,1.139,1.146],[1.123,1.111,1.117],[1.097,1.086,1.092],[1.073,1.063,1.068],[1.052,1.045,1.049],[1.035,1.030,1.033],[1.021,1.021,1.021],[1.011,1.013,1.012],[1.005,1.006,1.006],[1.002,1.002,1.002],[1.001,1.001,1.001]]+[[1,1,1]]*6)}
CM={'男':np.array([42.3,36.9]),'女':np.array([39.3,33.6])}
# Paley Tables I–IV, Avg. columns, with mature extension where necessary.
P={'男':np.array([[5.13,3.27,2.61,2.25,2,1.83,1.69,1.57,1.47,1.38,1.31,1.24,1.18,1.13,1.08,1.04,1.02,1.01,1],[5.04,3.21,2.56,2.22,2,1.82,1.68,1.57,1.47,1.38,1.31,1.24,1.18,1.12,1.06,1.03,1.01,1,1]]).T,'女':np.array([[4.63,2.94,2.39,2.05,1.82,1.66,1.53,1.43,1.33,1.26,1.19,1.13,1.07,1.03,1,1,1,1,1],[4.63,2.99,2.39,2.06,1.84,1.67,1.54,1.43,1.34,1.26,1.19,1.12,1.06,1.03,1,1,1,1,1]]).T}
PA=np.array([0,3,6,9,12,15,18,21,24,27,30,33,36,42,48,54,60,66,72,78,84,90,96,102,108,114,120,126,132,138,144,150,156,162,168,174,180,186,192,198,204,216])/12
PM={'男':[5.08,4.55,4.05,3.6,3.24,2.975,2.825,2.7,2.59,2.48,2.385,2.3,2.23,2.11,2,1.89,1.82,1.74,1.67,1.62,1.57,1.52,1.47,1.42,1.38,1.34,1.31,1.28,1.24,1.22,1.18,1.16,1.13,1.10,1.08,1.06,1.04,1.02,1.01,1.01,1,1],'女':[4.63,4.155,3.725,3.3,2.97,2.75,2.6,2.49,2.39,2.295,2.2,2.125,2.05,1.925,1.83,1.74,1.66,1.58,1.51,1.46,1.43,1.37,1.33,1.29,1.26,1.22,1.19,1.16,1.13,1.10,1.07,1.05,1.03,1.01,1]+[1]*7}
# velocity = quartic Bernstein polynomial on each interval; nonnegative coefficients.
K=np.unique(np.r_[0,.25,.5,.75,np.arange(1,18.01,.5)])
D=4; N=(len(K)-1)*(D+1); DT=np.diff(K)

def B(n,t):
    t=np.asarray(t); return np.stack([comb(n,j)*t**j*(1-t)**(n-j) for j in range(n+1)],axis=-1)

def integrated(t):
    t=np.atleast_1d(t); idx=np.clip(np.searchsorted(K,t,side='right')-1,0,len(DT)-1); u=(t-K[idx])/DT[idx]
    mat=np.zeros((len(t),N)); block=np.cumsum(B(D+1,u)[:,::-1],axis=1)[:,::-1][:,1:]*DT[idx,None]/(D+1)
    for i,k in enumerate(idx):
        mat[i,:k*(D+1)]=np.repeat(DT[:k]/(D+1),D+1); mat[i,k*(D+1):(k+1)*(D+1)]=block[i]
    return mat

def evaluate(t,x,order=0):
    t=np.atleast_1d(t); idx=np.clip(np.searchsorted(K,t,side='right')-1,0,len(DT)-1); u=(t-K[idx])/DT[idx]; coeff=x[1:].reshape(-1,D+1)[idx]
    if order==0:return x[0]+integrated(t)@x[1:]
    if order==1:return np.sum(B(D,u)*coeff,axis=1)
    if order==2:return np.sum(B(D-1,u)*np.diff(coeff,axis=1)*D/DT[idx,None],axis=1)
    raise ValueError(order)

Ahi=np.c_[np.ones(len(CA)),integrated(CA)]
# C1 velocity = C2 length, exact joins at every knot, including age 8.
E=[]
for i in range(len(DT)-1):
    j=1+i*(D+1); k=j+D+1
    a=np.zeros(N+1); a[j+D]=1; a[k]=-1; E.append(a)
    a=np.zeros(N+1); a[j+D]=D/DT[i]; a[j+D-1]=-D/DT[i]; a[k+1]=-D/DT[i+1]; a[k]=D/DT[i+1]; E.append(a)
# Zero terminal velocity and acceleration, compatible with plateau.
a=np.zeros(N+1);a[-1]=1;E.append(a)
a=np.zeros(N+1);a[-2]=1;E.append(a)
E=np.array(E)
# Integrated squared jerk: numerical Gauss-Legendre quadrature exact for polynomial squares.
gq,wq=np.polynomial.legendre.leggauss(5);u=(gq+1)/2
J=[]
for i,dt in enumerate(DT):
    dd=np.diff(np.eye(D+1),n=2,axis=0)*D*(D-1)/dt**2
    for row in (B(D-2,u)@dd)*np.sqrt(wq[:,None]*dt/2):
        z=np.zeros(N+1); z[1+i*(D+1):1+(i+1)*(D+1)]=row;J.append(z)
J=np.array(J)
# Low-age fit target, derived from Chinese healthy body-proportion curve; Paley only splits F/T.
# Penalty chosen as a modest modelling choice: 0.04 yr^5, no clinical claim.
LAMBDA=.04
# Shape assumption for the unobserved interval: no artificial pre-8 velocity rebound.
# Constrain Bernstein first differences from age 1 through 8, not post-8 observations.
S=[]
for i in range(len(DT)):
    if 1<=K[i] and K[i+1]<=8:
        for j in range(D):
            row=np.zeros(N+1); row[1+i*(D+1)+j+1]=1; row[1+i*(D+1)+j]=-1; S.append(row)
S=np.array(S)

def targets(sex):
    hp=PchipInterpolator(HA,H[sex]); pp=PchipInterpolator(np.arange(19),np.log(P[sex]),axis=0)
    a=HA; d=(pp(a)-pp(8)); d=d-d.mean(axis=1,keepdims=True)
    mf=C[sex][0,:2]*H[sex][-1]/hp(a)[:,None]*np.exp(d)
    return mf

def fit(yhi, ylow, maturity, target_ages=HA, lam=LAMBDA):
    # exact length anchors from published M, soft low targets, global curvature-change penalty
    A=np.c_[np.ones(len(target_ages)),integrated(target_ages)]
    # remove all coefficients forced zero by flat source intervals; also propagated through C1 constraints
    eq=np.r_[Ahi,E]; rhs=np.r_[yhi,np.zeros(len(E))]
    fixed=set()
    for i in range(len(CA)-1):
        if abs(yhi[i+1]-yhi[i])<1e-10:
            k=np.searchsorted(K,CA[i]); fixed.update(range(1+k*(D+1),1+(k+1)*(D+1)))
    fixed.update([N,N-1])
    # C1 continuity forces adjacent boundary and neighbour coefficients to zero.
    changed=True
    while changed:
        changed=False
        for i in range(len(DT)-1):
            j=1+i*(D+1); k=j+D+1
            for pair,second in [((j+D,j+D-1),(k,k+1)),((k,k+1),(j+D,j+D-1))]:
                if all(p in fixed for p in pair):
                    for p in second:
                        if p not in fixed:fixed.add(p);changed=True
    free=np.array([i for i in range(N+1) if i not in fixed]); e=eq[:,free]
    # discard dependent equality rows, verify full constraints after fit
    _,r,piv=qr(e.T,pivoting=True,mode='economic');rank=np.sum(abs(np.diag(r))>1e-9); ids=piv[:rank]; e=e[ids]; b=rhs[ids]
    bounds=[(0.001,maturity)]+[(0,None)]*(len(free)-1)
    sr=S[:,free]
    feas=linprog(np.zeros(len(free)),A_eq=e,b_eq=b,A_ub=sr,b_ub=np.zeros(len(sr)),bounds=bounds,method='highs')
    if not feas.success:raise RuntimeError(feas.message)
    # low node weight balanced; penalize excessive local velocity curvature over entire age axis
    ar=A[:,free]; jr=J[:,free]; Q=ar.T@ar+lam*jr.T@jr; c=ar.T@ylow
    def fun(z):return .5*z@Q@z-c@z
    def jac(z):return Q@z-c
    res=minimize(fun,feas.x,jac=jac,method='SLSQP',bounds=bounds,constraints=[LinearConstraint(e,b,b),LinearConstraint(sr,-np.inf,0)],options={'maxiter':1500,'ftol':1e-10})
    x=np.zeros(N+1);x[free]=res.x
    err=np.max(abs(eq@x-rhs));
    if not res.success or err>1e-7 or x[1:].min()<-1e-8 or np.max(S@x)>1e-8:raise RuntimeError((res.message,err,x[1:].min()))
    print('fit',res.nit,'equality error',err,flush=True)
    return x

# Build model, plus independent mean fit retaining all original rounded mean nodes.
MODELS={}; CHECK=[]
for sex in C:
    mf=targets(sex); mats=CM[sex]; xs=[]
    for j in range(2):xs.append(fit(mats[j]/C[sex][:,j],mats[j]/mf[:,j],mats[j]))
    # Fit mean using arithmetic mean of new F/T at dense low ages; exact rounded published mean thereafter.
    low=np.arange(0,8.001,.25); new_m=np.column_stack([mats[j]/evaluate(low,xs[j]) for j in range(2)]).mean(axis=1)
    mscale=mats.mean(); xs.append(fit(mscale/C[sex][:,2],mscale/new_m,mscale,low,lam=.004))
    MODELS[sex]=xs
    dense=np.linspace(0,18,18001); scales=np.r_[mats,mscale]
    for j,x in enumerate(xs):
        L=evaluate(dense,x); v=evaluate(dense,x,1); m=scales[j]/L
        err=np.max(np.abs(scales[j]/evaluate(CA,x)-C[sex][:,j]))
        # exact left and right analytic limits at 8, by coefficients
        k=np.searchsorted(K,8); a=x[1:].reshape(-1,D+1); vjump=a[k,0]-a[k-1,-1]; ajump=D*(a[k,1]-a[k,0])/DT[k]-D*(a[k-1,-1]-a[k-1,-2])/DT[k-1]
        # extrema from derivative sign changes, 6–8 and 6–10
        acc=evaluate(dense,x,2); ids=np.where((acc[:-1]<-1e-5)&(acc[1:]>1e-5))[0]; # report actual extrema robust below
        def extrema(lo,hi):
            mask=(dense>=lo)&(dense<=hi); aa=acc[mask]; tt=dense[mask]; nz=np.where(abs(aa)>1e-5)[0]; return ', '.join(f'{tt[nz[i+1]]:.2f}' for i in range(len(nz)-1) if aa[nz[i]]<0<aa[nz[i+1]]) or '无'
        CHECK.append([sex,['股骨','胫骨','均值'][j],float(err),float(v.min()),float(np.max(np.diff(m))),float(vjump),float(ajump),extrema(6,8),extrema(6,10),float(np.max(abs(evaluate(HA,x)-((mats[j]/mf[:,j]) if j<2 else evaluate(HA,x))))) if j<2 else None])
        assert err<1e-8 and v.min()>=-1e-8 and np.max(np.diff(m))<1e-8 and abs(vjump)<1e-8 and abs(ajump)<1e-8
print('CHECK',CHECK,flush=True)
# Export: reference sources and modelling decisions remain visible in every table.
HEADER=['年龄（岁）','月龄','中国正常LL P50(cm)','中国正常LL M','Paley 股骨M','Paley 胫骨M','Paley 均值M','化疗 股骨M','化疗 胫骨M','化疗 均值M（文献口径）','股胫算术均值','均值舍入/拟合差','股骨长度估计(cm)','胫骨长度估计(cm)','股骨G(cm)','胫骨G(cm)','股骨速度(cm/年)','胫骨速度(cm/年)','股骨加速度(cm/年²)','胫骨加速度(cm/年²)','股骨/胫骨长度比','旧版平均M','旧版股骨速度','旧版胫骨速度','数据性质']
old={}
oldpath=OUT/'中国化疗儿童生长潜能_平滑优化日龄.csv'
if oldpath.exists():
    with oldpath.open(encoding='utf-8-sig') as f:
        rr=list(csv.DictReader(f))
    for s in C:
        r=[q for q in rr if q['性别']==s]; a=np.array([float(q['年龄（岁）']) for q in r]); i=np.argsort(a);a=a[i]
        a,ii=np.unique(a,return_index=True); i=i[ii]
        old[s]=PchipInterpolator(a,np.array([[float(q[k]) for k in ['新版 化疗均值','股骨速度(cm/年)','胫骨速度(cm/年)']] for q in r])[i],axis=0)

def records(sex,a):
    a=np.asarray(a); xs=MODELS[sex]; mats=CM[sex]; scale=np.r_[mats,mats.mean()]; L=np.column_stack([evaluate(a,x) for x in xs]); M=scale/L
    # Replace numerical roundoff at exact published nodes by original decimal values.
    for i,z in enumerate(CA):M[np.isclose(a,z,atol=1e-10,rtol=0)]=C[sex][i]
    V=np.column_stack([evaluate(a,x,1) for x in xs[:2]]); acc=np.column_stack([evaluate(a,x,2) for x in xs[:2]])
    hp=PchipInterpolator(HA,H[sex])(np.minimum(a,8)); p=PchipInterpolator(np.arange(19),P[sex],axis=0)(a); pm=PchipInterpolator(PA,PM[sex])(a)
    prev=old[sex](a) if sex in old else np.full((len(a),3),np.nan)
    rows=[]
    for i,t in enumerate(a):
        h=float(hp[i]) if t<=8 else None; arithmetic=float(M[i,:2].mean()); typ='C｜低龄外推（未验证）' if t<8 else ('A｜Li 2016 表2原始节点' if np.any(np.isclose(t,CA,atol=1e-10,rtol=0)) else 'B｜保节点全局插值')
        rows.append([float(t),float(t*12),h,HM[sex]/h if h else None,*map(float,p[i]),float(pm[i])])
        # replace spread ordering: p is two columns, then pm, then all derived columns
        rows[-1]+= [*map(float,M[i]),arithmetic,float(M[i,2]-arithmetic),*map(float,L[i,:2]),*map(float,mats-L[i,:2]),*map(float,V[i]),*map(float,acc[i]),float(L[i,0]/L[i,1]),*[float(v) if np.isfinite(v) else None for v in prev[i]],typ]
        assert len(rows[-1])==len(HEADER)
    return rows

wb=Workbook.create()
def add(name,headers,rows,low=False):
    sh=wb.worksheets.add(name); n=len(headers); end=len(rows)+1
    sh.get_range_by_indexes(0,0,end,n).values=[headers]+rows
    sh.get_range_by_indexes(0,0,1,n).format={'fill':'#234B70','font':{'bold':True,'color':'#FFFFFF'},'wrap_text':True,'row_height':36,'vertical_alignment':'center'}
    sh.get_range_by_indexes(1,0,len(rows),n).format.row_height=19
    for i in range(n): sh.get_range_by_indexes(0,i,end,1).format.column_width=17 if i>1 else 13
    sh.freeze_panes.freeze_rows(1)
    if low:
        sh.get_range_by_indexes(1,0,len(rows),n-1).set_number_format('0.0000')
        sh.get_range_by_indexes(0,n-1,end,1).format.column_width=30
        for r,row in enumerate(rows,1):
            if row[0]<8:sh.get_range_by_indexes(r,7,1,5).format.fill='#FFF2CC'
            elif row[-1].startswith('A'):sh.get_range_by_indexes(r,7,1,3).format.fill='#E2F0D9'
    return sh
notes=[['用途','研究性估计，非临床验证标准；低龄真实病例不足。'],['中国正常数据','上传《中国儿童0至8岁下肢长真实参照数据.xlsx》P50及派生端点：男79.8、女73.2 cm；8岁后无核验数据，留空。'],['化疗数据','Li et al. 2016, Table 2；男女各21个半岁节点、每节点3项；Table 1成熟股骨/胫骨长度：男42.3/36.9，女39.3/33.6 cm。https://doi.org/10.4103/0366-6999.187849'],['Paley数据','Paley et al. 2000 Tables I–V；骨骼Avg.与整体Table V分别插值；成熟后按1延伸。https://doi.org/10.2106/00004623-200010000-00010'],['低龄目标','中国正常LL相对生长为主；Paley股胫对数比例差仅用于骨骼分离；8岁化疗M锚定。'],['全局模型','分段四次Bernstein速度；非负系数保证长度不减；节点间速度及加速度连续；最小化低龄长度偏差平方+0.04×积分jerk平方；均值0.004。'],['额外约束','1–8岁速度非增，目的是抑制缺数据区人为反弹，属于建模假设，不是所有儿童生理定律；未强制青春期峰值。'],['均值定义','文献均值单独平滑，保留126项全部原值；精确算术均值另列，避免掩盖舍入或独立拟合微差。均值模型不用于推算独立骨长。'],['速度解释','群体参考骨长曲线的一阶导数，并非个人实测增长速度；8岁后节点可造成局部极值。'],['年龄','日龄按365.25天/年，末行6574.5日为精确18岁；CSV额外包含8岁精确日龄2922。'],['旧版对比','若同目录存在上一版平滑优化日龄CSV，读取其值用于对照；不参与拟合。'],['限制','不得把平滑性或与Paley接近视为低龄临床准确性；无中国正常股胫独立连续数据；不估计真实化疗因果效应。']]
sh=add('说明与来源',['项目','说明'],notes);sh.get_range('A:A').format.column_width=24;sh.get_range('B:B').format.column_width=100;sh.get_range('B2:B13').format.wrap_text=True;sh.get_range('A2:B13').format.row_height=56
for sex in C:
    name='男童' if sex=='男' else '女童'
    for suffix,a in [('整岁',np.arange(19)),('月龄',np.arange(217)/12)]:
        rows=records(sex,a);sh=add(name+'_'+suffix,HEADER,rows,True)
        if suffix=='整岁':
            for title,cols,pos in [('平均M对比',[6,9,21],('AA2','AL17')),('股骨与胫骨速度（cm/年）',[16,17,22,23],('AA19','AL35')),('股骨与胫骨加速度（cm/年²）',[18,19],('AA37','AL53'))]:
                # Monthly resolution charts instead of annual straight-line appearance.
                pass
    # plots using month data, full age plus 5–10 focus to reveal any artifacts
    sh=wb.worksheets.get_item(name+'_月龄'); end=218
    for title,cols,pos,lo,hi in [('平均M：Paley、新版、旧版',['G','J','V'],('AA2','AM18'),0,18),('股胫骨速度（cm/年）',['Q','R','W','X'],('AA20','AM36'),0,18),('5–10岁局部速度（cm/年）',['Q','R','W','X'],('AA38','AM54'),5,10),('5–10岁局部加速度（cm/年²）',['S','T'],('AA56','AM72'),5,10)]:
        chart=sh.charts.add('line',{'title':title,'has_legend':True}); chart.legend.position='bottom'; start=2+lo*12; stop=2+hi*12
        for col in cols:
            if col in ('V','W','X') and sex not in old:continue
            label=HEADER[ord(col)-65]; se=chart.series.add(label);se.category_formula=f"'{sh.name}'!$A${start}:$A${stop}";se.formula=f"'{sh.name}'!${col}${start}:${col}${stop}"
        chart.set_position(*pos); chart.x_axis.tick_label_interval=12 if lo==0 else 6; chart.x_axis.number_format_code='0.0'
add('化疗原始节点',['性别','年龄','股骨M','胫骨M','均值M'],[[s,float(a),*map(float,r)] for s in C for a,r in zip(CA,C[s])])
add('正常原始节点',['性别','年龄','P50(cm)','成熟端点(cm)','派生M'],[[s,float(a),float(h),HM[s],float(HM[s]/h)] for s in C for a,h in zip(HA,H[s])])
add('Paley原始节点',['性别','年龄','股骨Avg','胫骨Avg','Table V均值（原节点）'],[[s,float(a),float(P[s][int(a),0]) if a==int(a) else None,float(P[s][int(a),1]) if a==int(a) else None,float(PM[s][np.where(PA==a)[0][0]]) if np.any(PA==a) else None] for s in C for a in np.unique(np.r_[PA,np.arange(19)])])
checksh=add('数值核查',['性别','曲线','原节点最大误差','最小速度','最大M增量','8岁速度跳差','8岁加速度跳差','6–8岁速度谷值年龄','6–10岁速度谷值年龄','低龄目标最大骨长偏差(cm)'],CHECK)
checksh.get_range('C2:G7').set_number_format('0.0000000000');checksh.get_range('H:I').format.column_width=26;checksh.get_range('J:J').format.column_width=28
# Validation sheet: actual sampled derivatives at the splice and before/after, including original source intervals.
vr=[]
for sex in C:
    for j,x in enumerate(MODELS[sex][:2]):
        for a in [5,6,7,7.5,8,8.5,9,9.5,10,11,12,13,14,15,16,17,18]:
            vr.append([sex,['股骨','胫骨'][j],a,float(evaluate([a],x,1)[0]),float(evaluate([a],x,2)[0]),float(CM[sex][j]/evaluate([a],x)[0])])
add('速度专项核查',['性别','骨骼','年龄','速度(cm/年)','加速度(cm/年²)','乘数M'],vr)
# Daily grid includes exactly 8 and 18; 8 is already an integer day at this convention.
days=np.r_[np.arange(6575,dtype=float),18*365.25]; ages=days/365.25
with (OUT/'中国化疗儿童生长潜能_全局平滑日龄.csv').open('w',encoding='utf-8-sig',newline='') as f:
    w=csv.writer(f);w.writerow(['性别','日龄（末行精确18岁）']+HEADER)
    for sex in C:
        for d,row in zip(days,records(sex,ages)):w.writerow([sex,d]+row)
# Diagnostics and export.
print(wb.inspect({'kind':'table','range':'男童_整岁!A1:L4','table_max_rows':4,'table_max_cols':12}).ndjson)
print(wb.inspect({'kind':'match','search_term':'#REF!|#DIV/0!|#VALUE!|#NAME\\?|#N/A','options':{'use_regex':True,'max_results':20}}).ndjson)
try:wb.render({'sheet_name':'男童_整岁','range':'A1:L10','scale':1.2}).save(str(OUT/'_global_preview.png'))
except Exception as e:print('Preview rendering not available:',e)
SpreadsheetFile.export_xlsx(wb).save(str(OUT/'中国化疗儿童生长潜能_全局平滑版.xlsx'))
print('Output complete',flush=True)
