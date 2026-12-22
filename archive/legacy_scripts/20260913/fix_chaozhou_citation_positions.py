from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import zipfile
from copy import deepcopy
from pathlib import Path

from lxml import etree


BASE = Path(r"F:\论文监控\thesis-workflow-new-2026-3-9\thesis-workflow-new-2026-1-29")
SOURCE = BASE / r"output\chaozhou_final_safe_revision\潮州智联大厦空调工程设计_安全终稿_目录题注引用页码分页完成版.docx"
OUTPUT = BASE / r"output\chaozhou_final_safe_revision\潮州智联大厦空调工程设计_引用自然化修正版.docx"
REPORT = BASE / r"output\chaozhou_final_safe_revision\citation_position_fix_report.json"

NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
}
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


TARGETED_REWRITES = {
    "查询文献[5]查得,潮州市的室外设计参数如下表1-1所示：":
        "潮州市室外设计参数按设计规范取值，结果见表1-1[5]：",
    "基于潮州智联大厦的所属情况,根据文献[5]表3.0.2,查得潮州市室内设计参数,确定潮州智联大厦各功能室的室内设计参数如下表1-2所示：":
        "结合潮州智联大厦的建筑功能，并按表3.0.2选取室内设计参数，各功能房间参数见表1-2[5]：",
    "本设计潮州智联大厦属于甲类公共建筑[4],地处潮州市,属于夏热冬暖地区,根据文献[6]相关要求,选取各围护结构的热工参数[7]如下表2-1所示：":
        "潮州智联大厦属于甲类公共建筑，位于夏热冬暖地区。围护结构热工参数按相关规范和设计手册选取，结果见表2-1[4,6-7]：",
    "根据文献[8],房间上层和下层均为空调房间,因此计算时不考虑楼板的传热负荷。根据文献[6],房间工作时间为每日的7：00-18：00。":
        "房间上层和下层均为空调房间，计算时不考虑楼板传热负荷；房间工作时间按每日7:00-18:00取值[6,8]。",
    "Δ——负荷温度的地点修正值,根据文献[7]取Δ=0；":
        "Δ——负荷温度的地点修正值，本设计取Δ=0[7]；",
    "根据文献[7]，因为外墙的衰减系数β为0.68，所以可得，建筑外墙、架空楼板或屋面传热形成计算时刻冷负荷Qτ（W）按照公式（2-1）计算：":
        "外墙衰减系数β取0.68，建筑外墙、架空楼板或屋面传热形成的计算时刻冷负荷Qτ（W）按公式（2-1）计算[7]：",
    "qf——电器设备功率密度，W/m2，根据文献[5]取；":
        "qf——电器设备功率密度，W/m2，按规范取值[5]；",
    "根据文献[7],办公室空调电器设备散热量按照公式（2-8）计算：":
        "办公室电器设备散热量按公式（2-8）计算[7]：",
    "根据文献[7],办公楼内设备通过显热散热形成的冷负荷按照公式（2-9）计算：":
        "办公楼设备显热散热形成的冷负荷按公式（2-9）计算[7]：",
    "qf——电器设备功率密度，W/m2，根据文献[5]取；":
        "qf——电器设备功率密度，W/m2，按规范取值[5]；",
    "根据文献[7]可计算得,设备冷负荷如下表2-12所示：":
        "按上述方法计算得到的设备冷负荷见表2-12[7]：",
    "该房间在南端有4个相同外窗，面积均为2.25，总面积9，为根据文献[7],经过外窗温差传热所形成的冷负荷可按照公式（2-2）计算：":
        "该房间南侧设4个相同外窗，单个面积为2.25m2，总面积为9m2。外窗温差传热形成的冷负荷按公式（2-2）计算[7]：",
    "a——窗框修正系数,根据文献[7]取a=1.24；":
        "a——窗框修正系数，本设计取a=1.24[7]；",
    "δ——地点修正系数,根据文献[7]取δ=0。":
        "δ——地点修正系数，本设计取δ=0[7]。",
    "在本设计中,根据文献[7],外窗内侧配备了内置遮阳设施,具体为浅灰色的活动百叶,其遮阳系数为0.75；外窗选用了普通中空玻璃,其间隔层厚度为6毫米；窗框则采用了普通铝合金材料,窗框比为20％。针对通过外窗进入室内的太阳辐射热负荷,采用了公式（2-3）来进行计算；":
        "本设计外窗内侧设置浅灰色活动百叶，遮阳系数取0.75；外窗采用普通中空玻璃，间隔层厚度为6mm，窗框采用普通铝合金，窗框比为20%。通过外窗进入室内的太阳辐射热负荷按公式（2-3）计算[7]；",
    "式中,Xg——外窗的构造修正系数,根据文献[7]表20.5-1得Xg=0.65；":
        "式中，Xg——外窗构造修正系数，本设计取Xg=0.65[7]；",
    "xd——地点修正系数,根据文献[7]表20.5-2得xd=1；":
        "xd——地点修正系数，本设计取xd=1[7]；",
    "xz——内遮阳系数,根据文献[7]表20.5-4得xz=0.75；":
        "xz——内遮阳系数，本设计取xz=0.75[7]；",
    "根据GB55015-2021建筑节能与可再生能源利用通用规范[6],该办公室人员工作时间为每天7:00-18:00,总共11个小时。":
        "按《建筑节能与可再生能源利用通用规范》相关要求，该办公室人员工作时间取每天7:00-18:00，共11h[6]。",
    "根据文献[7],电化教研室内人体显热的冷负荷按照公式（2-4）计算：":
        "电化教研室人体显热冷负荷按公式（2-4）计算[7]：",
    "式中,φ——群集系数，根据文献[7]表20.7-2查得群集系数；":
        "式中，φ——群集系数，按人员活动类型取值[7]；",
    "——一名成年男子的显热散热量，根据文献[7]表20.7-3得。":
        "——一名成年男子的显热散热量，按设计手册取值[7]。",
    "n——空调区域内总人数，根据文献[6]得，电化教研室人员密度为，故人；":
        "n——空调区域内总人数，按人员密度计算确定[6]；",
    "根据文献[7],电化教研室内人体潜热的冷负荷按照公式（2-5）计算：":
        "电化教研室人体潜热冷负荷按公式（2-5）计算[7]：",
    "q2——一名成年男子的潜热散热量,根据文献[7]表20.7-3得q2=73W。":
        "q2——一名成年男子的潜热散热量，本设计取q2=73W[7]。",
    "根据文献[7],电化教研室内人体的散湿量按照公式（2-6）计算：":
        "电化教研室人体散湿量按公式（2-6）计算[7]：",
    "式中g——成年男子每小时散热量,根据文献[6]表20.7-3得g=109（g/h）。":
        "式中，g——成年男子每小时散湿量，本设计取g=109g/h[6]。",
    "参考文献[7],房间灯具散热形成的冷负荷可按照公式（2-7）计算：":
        "房间灯具散热形成的冷负荷按公式（2-7）计算[7]：",
    "N——灯具安装功率,根据文献[7]表20.8-1得N=18×67.49=1214.82W；":
        "N——灯具安装功率，本设计取N=18×67.49=1214.82W[7]；",
    "根据文献[6]，结合电化教研室的建筑类型，2001电化教研室取人均新风量为，该房间人数为17人，则。":
        "结合电化教研室的建筑类型，2001电化教研室按人均新风量确定新风需求，该房间人数为17人[6]。",
    "由于设计时一期建筑二层的2001电化教研室无局部排风系统，所以Lp1=0，根据文献[6]，由于，此时换气次数为0.7次/h，根据公式（2-10）计算：":
        "由于一期二层2001电化教研室无局部排风系统，故Lp1=0；此时换气次数取0.7次/h，并按公式（2-10）计算[6]：",
    "潮州智联大厦的建筑一期一层层高分为4.2m,二到三层均为3.6m,建筑二期一层为3.9m,二到四层均3.6m,层高均不高于5m,根据文献[7]得,将此时空调气流组织分布要求展示在表5-1中：":
        "潮州智联大厦一期一层层高为4.2m，二至三层层高均为3.6m；二期一层层高为3.9m，二至四层层高均为3.6m，各层层高均不高于5m。空调气流组织分布要求见表5-1[7]：",
    "由于不能让侧送风直接进入工作区,需要一定的高度使气射流混合,此区域为射流混合区,查阅手册[6]P395式5-3-7,本房间需保证的最小高度如下式":
        "侧送风不宜直接进入工作区，需要预留一定高度使射流充分混合，该区域为射流混合区。本房间需保证的最小高度按式5-3-7计算[6]：",
    "查手册[9]P1890式25.2-12,有":
        "按式25.2-12可得[9]：",
    "安装和维修风机盘管需要预留出一定的空间,风机盘管距离墙设置为1m,不保证区距离墙设置为0.5m,工作区选取2m,以上数据取自手册[9]P1890,则射流总长度：":
        "考虑风机盘管安装与检修空间，风机盘管距墙取1m，不保证区距墙取0.5m，工作区长度取2m，则射流总长度为[9]：",
    "查手册[6]P393表5-3-2知射流的最小相对射程":
        "由表5-3-2可知，射流最小相对射程为[6]：",
    "双层百叶风口为初步选择，尺寸为，查文献[12]P167表5-2特性系数，此时风口面积当量直径为":
        "初步选择双层百叶风口，按表5-2选取特性系数，此时风口面积当量直径为[12]：",
    "查手册[9]P1888表25.2-1规定,有：一般办公室的侧送最大送风速度要小于6m/s,此时已满足要求。":
        "按表25.2-1，一般办公室侧送最大送风速度应小于6m/s，本设计取值满足要求[9]。",
    "根据文献[6]表5-3-2，回流区风速即工作区风速需满足0.2-0.3m/s，这里取0.3m/s；又查文献[9]P394式5-3-2，可得下式：":
        "回流区风速即工作区风速宜取0.2-0.3m/s，本设计取0.3m/s，并按式5-3-2计算[6,9]：",
    "查手册[6]P393式5-3-1,有下式":
        "按式5-3-1可得[6]：",
    "查手册[6]p393表5-3-1,查得":
        "由表5-3-1可得[6]：",
    "查文献[12]P172式5-23,有下式":
        "按式5-23可得[12]：",
    "查文献[12]P171图5-13曲线1,K1=1；由于只有一股射流,因此射流不会重合,所以K2=1；又因为本房间射流不属于垂直射流,因此不考虑K3。将各项数据代入式6-5：":
        "根据图5-13曲线1取K1=1；由于只有一股射流，射流不会重合，故K2=1；本房间射流不属于垂直射流，因此不考虑K3。将各项数据代入式6-5[12]：",
    "根据文献[14],对于fluent模拟的房间内部空气流动符合连续性方程、动量守恒方程和能量守恒方程,具体如下。":
        "Fluent模拟中，房间内部空气流动满足连续性方程、动量守恒方程和能量守恒方程，具体如下[14]。",
    "根据文献[7]的指引,确定公共建筑的风管内空气流速应符合下表6-1中的规范要求。":
        "公共建筑风管内空气流速按设计手册取值，要求见表6-1[7]。",
    "根据文献[16],可以得知送风管为枝状管网,采用假定流速法进行计算；根据文献[16]查得,其管段不平衡率一般应低于15%,下面以管段1为例进行水力计算。":
        "送风管为枝状管网，采用假定流速法进行计算；管段不平衡率一般应低于15%。下面以管段1为例进行水力计算[16]。",
    "计算结果v1=6.96m/s符合文献[7]要求的风管主管的风速设计要求,即符合规范规定。":
        "计算结果v1=6.96m/s，满足风管主管风速设计要求[7]。",
    "根据文献[16]查得,当v1=6.96m/s,DV=667mm时,管段的比摩阻Rm=0.72Pa/m。":
        "当v1=6.96m/s、DV=667mm时，管段比摩阻Rm=0.72Pa/m[16]。",
    "根据图6-1可以看出,在四层新风管的设计中管段1中接有一个圆风管十字形分流四通,根据文献[16]查得,该四通设备ξ=0.9,故管段1的局部阻力为：":
        "由图6-1可知，四层新风管管段1接有一个圆风管十字形分流四通，该四通局部阻力系数ξ取0.9，故管段1的局部阻力为[16]：",
    "根据文献[16]查得，当，时；计算得到管段1得。":
        "按相关水力计算资料取值并计算，可得到管段1的计算结果[16]。",
    "根据智联大厦建筑图纸,一期和二期均设置了水管管井,水系统采用管井内垂直管道向各楼层分配水量的方式。建筑内的空气处理机组、风机盘管和新风系统通过水平管道与垂直立管相连；风机盘管产生的冷凝水则通过冷凝水管排至各层卫生间。由于建筑左右跨度较大,左右两侧房间划分为相对独立的分区,并分别由两套立管承担供回水。管道设计以减小压力损失和保证水量分配均匀为原则[7],主回路管径为50-100毫米,分支回路管径为20-50毫米,同时进行保温处理以减少冷量损失。":
        "根据智联大厦建筑图纸，一期和二期均设置水管管井，水系统采用管井内垂直管道向各楼层分配水量的方式。建筑内空气处理机组、风机盘管和新风系统通过水平管道与垂直立管相连；风机盘管冷凝水则通过冷凝水管排至各层卫生间。由于建筑左右跨度较大，左右两侧房间划分为相对独立的分区，并分别由两套立管承担供回水。管道设计以减小压力损失和保证水量分配均匀为原则，主回路管径为50-100mm，分支回路管径为20-50mm，同时进行保温处理以减少冷量损失[7]。",
    "根据文献[16],水管管径可以按照公式（7-1）计算：":
        "水管管径可按公式（7-1）计算[16]：",
    "根据文献[16],本次设计选择假定流速法计算,下面取立管2供水管段FG3为例子进行说明。":
        "本设计采用假定流速法进行计算，下面以立管2供水管段FG3为例说明[16]。",
    "根据文献[16],水管管径按公式（7-2）计算：":
        "水管管径按公式（7-2）计算[16]：",
    "根据文献[16]可得,水管摩擦损失按照公式（7-3）计算：":
        "水管摩擦损失按公式（7-3）计算[16]：",
    "根据文献[16]查得,当v1=0.61m/s,DV=32mm时,比摩阻Rm=134.37Pa/m。得管道段FG2的沿程阻力为Pm=303Pa。":
        "当v1=0.61m/s、DV=32mm时，比摩阻Rm=134.37Pa/m，管道段FG2的沿程阻力为Pm=303Pa[16]。",
    "根据文献[16]可得,管段局部损失按照公式（7-4）计算：":
        "管段局部损失按公式（7-4）计算[16]：",
    "在工程设计中水管的三通和弯头都会对水管中的水产生局部阻力。根据文献[14]查得相关管段的局部阻力系数大小为ξ=1.5,带入公式7-4得FG2的局部阻力。":
        "工程设计中，水管三通和弯头会产生局部阻力。相关管段局部阻力系数取ξ=1.5，代入公式（7-4）可得FG2的局部阻力[14]。",
    "不满足[9]P1143页中不平衡率ε需小于15%的要求。":
        "不满足不平衡率ε需小于15%的要求[9]。",
    "根据文献[7]的建议,冷凝水支管坡度不宜小于0.010,干管坡度不宜小于0.003。本设计中,冷凝水干管坡度取0.003,支管坡度取0.010,使空调末端产生的冷凝水能够经管道排至楼层公共卫生间。冷凝水管设计时,应综合考虑材料性能、管径大小、系统排水量和现场布置条件,保证排水顺畅,并减少后期运行中的渗漏和积水问题。":
        "冷凝水支管坡度不宜小于0.010，干管坡度不宜小于0.003。本设计中，冷凝水干管坡度取0.003，支管坡度取0.010，使空调末端产生的冷凝水能够经管道排至楼层公共卫生间。冷凝水管设计时，应综合考虑材料性能、管径大小、系统排水量和现场布置条件，保证排水顺畅，并减少后期运行中的渗漏和积水问题[7]。",
    "根据文献[7]表26.5-14得冷凝水管的管径选择条件如下表7-3所示：":
        "冷凝水管管径选择条件见表7-3[7]：",
    "根据文献[7],水泵的流量选择具有安全富裕量10-20%,本次设计取10%；水泵流量G（m3/h）按照下式（9-1）计算：":
        "水泵流量选择需考虑10%-20%的安全裕量，本设计取10%；水泵流量G（m3/h）按式（9-1）计算[7]：",
    "本次设计的机组供回水温度取7℃/12℃,根据文献[16]查得，此时水的密度，水的比热容,二期建筑总冷负荷504.82kW。将数据带入公式（9-1）计算得出：":
        "本设计机组供回水温度取7℃/12℃，按该工况取水的密度和比热容，二期建筑总冷负荷为504.82kW。将数据代入公式（9-1）计算可得[16]：",
    "根据文献[7],水泵流扬程可以按照公式（9-2）计算：":
        "水泵扬程可按公式（9-2）计算[7]：",
    "根据前文数据，选择设备主机压降为，B座水系统最不利环路阻力为，根据文献[16]，计算保留1.2倍的安全富裕量，可以得到冷冻水系统总阻力，水的密度，将数据带到公式（9-2）得：":
        "根据前文数据，选取设备主机压降和水系统最不利环路阻力，并保留1.2倍安全裕量，可得到冷冻水系统总阻力。将水的密度等参数代入公式（9-2）可得[16]：",
    "依据文献[16]第26页关于膨胀水箱的相关阐述,膨胀水箱的主要作用如下：①容纳膨胀水,因水温差异易致使管道内液体体积产生变化。②定压,维持水系统压力的稳定。本次设计的为机械循环系统,膨胀水箱应置于循环水泵吸入口之前,其连接点亦称作定压点,以二期建筑为例。":
        "膨胀水箱主要用于容纳系统膨胀水量，并维持水系统压力稳定。对于机械循环系统，膨胀水箱宜设置在循环水泵吸入口之前，其连接点也称为定压点。本设计以二期建筑为例进行计算[16]。",
    "膨胀水箱的有效容积可依据文献[16]第27页的式2 - 4 - 1计算得出,如下：":
        "膨胀水箱有效容积按式2-4-1计算[16]：",
    "查手册[9]P2034表26.8-9进行选型,膨胀水箱的具体参数见下表9-5：":
        "按表26.8-9进行选型，膨胀水箱具体参数见表9-5[9]：",
    "同理可得,方案二LSBLGRF360/R4风冷热泵的能效比为3.3,方案三LSBL350HE水冷冷水机组的能效比为6.05。根据《建筑节能与可再生能源利用通用规范》[6],夏热冬暖地区定频螺杆式水冷冷水机组COP应大于5.60,定频螺杆式风冷机组COP应大于3.20,因此所选机组均满足能效要求。方案一、方案二的名义工况制冷量均大于建筑冷负荷305.2kW,可满足制冷需求；方案三COP为6.05,高于风冷方案,说明水冷机组在能效方面具有优势。":
        "同理可得，方案二LSBLGRF360/R4风冷热泵的能效比为3.3，方案三LSBL350HE水冷冷水机组的能效比为6.05。按《建筑节能与可再生能源利用通用规范》，夏热冬暖地区定频螺杆式水冷冷水机组COP应大于5.60，定频螺杆式风冷机组COP应大于3.20，因此所选机组均满足能效要求。方案一、方案二的名义工况制冷量均大于建筑冷负荷305.2kW，可满足制冷需求；方案三COP为6.05，高于风冷方案，说明水冷机组在能效方面具有优势[6]。",
}


COMPLEX_REWRITES = {
    "根据文献[7]，因为外墙的衰减系数β为0.68，所以可得，建筑外墙、架空楼板或屋面传热形成计算时刻冷负荷Qτ（W）按照公式（2-1）计算：": [
        "外墙衰减系数β取0.68，因此可得",
        ("complex", 0),
        "，建筑外墙、架空楼板或屋面传热形成计算时刻冷负荷Qτ（W）按公式（2-1）计算[7]：",
    ],
    "qf——电器设备功率密度，W/m2，根据文献[5]取；": [
        "qf——电器设备功率密度，W/m2，本设计取",
        ("complex", 0),
        "[5]；",
    ],
    "该房间在南端有4个相同外窗，面积均为2.25，总面积9，为根据文献[7],经过外窗温差传热所形成的冷负荷可按照公式（2-2）计算：": [
        "该房间南端有4个相同外窗，面积均为2.25",
        ("complex", 0),
        "，总面积9",
        ("complex", 1),
        "。外窗温差传热形成的冷负荷按公式（2-2）计算[7]：",
    ],
    "式中,φ——群集系数，根据文献[7]表20.7-2查得群集系数；": [
        "式中，φ——群集系数，按人员活动类型取",
        ("complex", 0),
        "[7]；",
    ],
    "——一名成年男子的显热散热量，根据文献[7]表20.7-3得。": [
        ("complex", 0),
        "——一名成年男子的显热散热量，本设计取",
        ("complex", 1),
        "[7]。",
    ],
    "n——空调区域内总人数，根据文献[6]得，电化教研室人员密度为，故人；": [
        "n——空调区域内总人数，按人员密度",
        ("complex", 0),
        "计算，故",
        ("complex", 1),
        "人[6]；",
    ],
    "根据文献[6]，结合电化教研室的建筑类型，2001电化教研室取人均新风量为，该房间人数为17人，则。": [
        "结合电化教研室建筑类型，2001电化教研室人均新风量取",
        ("complex", 0),
        "，房间人数为17人，则",
        ("complex", 1),
        "[6]。",
    ],
    "由于设计时一期建筑二层的2001电化教研室无局部排风系统，所以Lp1=0，根据文献[6]，由于，此时换气次数为0.7次/h，根据公式（2-10）计算：": [
        "由于一期二层2001电化教研室无局部排风系统，所以Lp1=0；当",
        ("complex", 0),
        "时，换气次数取0.7次/h，并按公式（2-10）计算[6]：",
    ],
    "双层百叶风口为初步选择，尺寸为，查文献[12]P167表5-2特性系数，此时风口面积当量直径为": [
        "初步选择双层百叶风口，尺寸为",
        ("complex", 0),
        "，按表5-2选取特性系数",
        ("complex", 1),
        "，此时风口面积当量直径为[12]：",
    ],
    "根据文献[16]查得，当，时；计算得到管段1得。": [
        "当",
        ("complex", 0),
        "，",
        ("complex", 1),
        "时，",
        ("complex", 2),
        "；计算得到管段1的沿程阻力",
        ("complex", 3),
        "[16]。",
    ],
    "本次设计的机组供回水温度取7℃/12℃,根据文献[16]查得，此时水的密度，水的比热容,二期建筑总冷负荷504.82kW。将数据带入公式（9-1）计算得出：": [
        "本设计机组供回水温度取7℃/12℃，此时水的密度",
        ("complex", 0),
        "，水的比热容",
        ("complex", 1),
        "，二期建筑总冷负荷504.82kW。将数据代入公式（9-1）计算可得[16]：",
    ],
    "根据前文数据，选择设备主机压降为，B座水系统最不利环路阻力为，根据文献[16]，计算保留1.2倍的安全富裕量，可以得到冷冻水系统总阻力，水的密度，将数据带到公式（9-2）得：": [
        "根据前文数据，设备主机压降为",
        ("complex", 0),
        "，水系统最不利环路阻力为",
        ("complex", 1),
        "，并保留1.2倍安全裕量。将水的密度等参数代入公式（9-2）可得[16]：",
        ("complex", 2),
        "，其中",
        ("complex", 3),
        "，",
        ("complex", 4),
    ],
}


def package_counts(path: Path) -> dict[str, int]:
    with zipfile.ZipFile(path) as zf:
        names = zf.namelist()
        xml = zf.read("word/document.xml").decode("utf-8", errors="ignore")
    return {
        "media": sum(1 for name in names if name.startswith("word/media/")),
        "embeddings": sum(1 for name in names if name.startswith("word/embeddings/")),
        "objects": xml.count("<w:object"),
        "drawings": xml.count("<w:drawing"),
        "tables_xml": xml.count("<w:tbl>"),
        "omml": xml.count("<m:oMath"),
        "error_refs": xml.count("错误!未找到引用源"),
    }


def rewrite_document_xml(path: Path, data: bytes) -> None:
    fd, temp_name = tempfile.mkstemp(suffix=".docx", dir=str(path.parent))
    os.close(fd)
    tmp = Path(temp_name)
    tmp.unlink(missing_ok=True)
    with zipfile.ZipFile(path, "r") as src, zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            dst.writestr(item, data if item.filename == "word/document.xml" else src.read(item.filename))
    tmp.replace(path)


def text_of(elem: etree._Element) -> str:
    return "".join(t.text or "" for t in elem.xpath(".//w:t", namespaces=NS))


def is_in_table(p: etree._Element) -> bool:
    return any(a.tag == W + "tc" for a in p.iterancestors())


def has_complex_content(p: etree._Element) -> bool:
    return bool(p.xpath(".//w:drawing|.//w:object|.//m:oMath|.//m:oMathPara|.//w:fldChar|.//w:instrText|.//w:fldSimple", namespaces=NS))


def clone_first_rpr(p: etree._Element) -> etree._Element | None:
    for run in p.xpath("./w:r", namespaces=NS):
        rpr = run.find(W + "rPr")
        if rpr is not None:
            return deepcopy(rpr)
    return None


def set_superscript(run: etree._Element) -> None:
    rpr = run.find(W + "rPr")
    if rpr is None:
        rpr = etree.Element(W + "rPr")
        run.insert(0, rpr)
    for child in list(rpr):
        if child.tag == W + "vertAlign":
            rpr.remove(child)
    va = etree.Element(W + "vertAlign")
    va.set(W + "val", "superscript")
    rpr.append(va)


def make_run(text: str, template: etree._Element | None, superscript: bool = False) -> etree._Element:
    run = etree.Element(W + "r")
    if template is not None:
        run.append(deepcopy(template))
    if superscript:
        set_superscript(run)
    t = etree.SubElement(run, W + "t")
    if text.startswith(" ") or text.endswith(" "):
        t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    t.text = text
    return run


def is_formula_or_object_child(child: etree._Element) -> bool:
    if child.tag.startswith("{http://schemas.openxmlformats.org/officeDocument/2006/math}"):
        return True
    raw = etree.tostring(child, encoding="unicode")
    return any(marker in raw for marker in ("<w:object", "OLEObject", "<m:oMath", "<m:oMathPara"))


def complex_children(p: etree._Element) -> list[etree._Element]:
    return [child for child in p if child.tag != W + "pPr" and is_formula_or_object_child(child)]


def split_runs(text: str, template: etree._Element | None) -> list[etree._Element]:
    runs: list[etree._Element] = []
    normalized = text
    pos = 0
    for match in re.finditer(r"\[\d+(?:\s*[-,]\s*\d+)*\]", normalized):
        if match.start() > pos:
            runs.append(make_run(normalized[pos:match.start()], template, False))
        runs.append(make_run(re.sub(r"\s+", "", match.group(0)), template, True))
        pos = match.end()
    if pos < len(normalized):
        runs.append(make_run(normalized[pos:], template, False))
    return runs


def replace_visible_text(p: etree._Element, text: str) -> None:
    template = clone_first_rpr(p)
    for child in list(p):
        if child.tag != W + "pPr":
            p.remove(child)
    for run in split_runs(text, template):
        p.append(run)


def replace_complex_paragraph(p: etree._Element, parts: list) -> None:
    template = clone_first_rpr(p)
    complex_items = complex_children(p)
    for child in list(p):
        if child.tag != W + "pPr":
            p.remove(child)
    for part in parts:
        if isinstance(part, tuple) and part[0] == "complex":
            idx = part[1]
            if idx < len(complex_items):
                p.append(deepcopy(complex_items[idx]))
            continue
        for run in split_runs(str(part), template):
            p.append(run)


def is_bad_citation_position(text: str) -> bool:
    if "文献[" in text or "手册[" in text or "规范[" in text:
        return True
    for match in re.finditer(r"\[\d+(?:[-,，]\d+)*\]", text):
        after = text[match.end():match.end() + 1]
        if after and after not in "，。；;：:、）) ]\t\r\n":
            return True
    return False


def audit_bad_positions(root: etree._Element) -> list[dict]:
    bad = []
    in_refs = False
    for idx, p in enumerate(root.xpath(".//w:p", namespaces=NS)):
        text = text_of(p)
        if text.strip() == "参考文献":
            in_refs = True
            continue
        if in_refs or not re.search(r"\[\d+(?:[-,，]\d+)*\]", text):
            continue
        if is_bad_citation_position(text):
            bad.append({"index": idx, "text": text})
    return bad


def main() -> None:
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(SOURCE, OUTPUT)
    before = package_counts(OUTPUT)
    with zipfile.ZipFile(OUTPUT) as zf:
        root = etree.fromstring(zf.read("word/document.xml"))

    changed = []
    for idx, p in enumerate(root.xpath(".//w:p", namespaces=NS)):
        if is_in_table(p):
            continue
        old = text_of(p)
        if old in COMPLEX_REWRITES and has_complex_content(p):
            replace_complex_paragraph(p, COMPLEX_REWRITES[old])
            changed.append({"index": idx, "old": old, "new": text_of(p), "mode": "complex_preserve_objects"})
            continue
        if has_complex_content(p):
            continue
        new = TARGETED_REWRITES.get(old)
        if not new:
            continue
        replace_visible_text(p, new)
        changed.append({"index": idx, "old": old, "new": new, "mode": "plain"})

    data = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone="yes")
    rewrite_document_xml(OUTPUT, data)

    with zipfile.ZipFile(OUTPUT) as zf:
        final_root = etree.fromstring(zf.read("word/document.xml"))
    after = package_counts(OUTPUT)
    bad = audit_bad_positions(final_root)
    superscript_bad = []
    for idx, p in enumerate(final_root.xpath(".//w:p", namespaces=NS)):
        text = text_of(p)
        if not re.search(r"\[\d+(?:[-,，]\d+)*\]", text):
            continue
        super_text = "".join(t.text or "" for t in p.xpath(".//w:r[w:rPr/w:vertAlign[@w:val='superscript']]//w:t", namespaces=NS))
        for marker in re.findall(r"\[\d+(?:[-,，]\d+)*\]", text):
            if marker.replace("，", ",") not in super_text.replace("，", ","):
                superscript_bad.append({"index": idx, "text": text, "marker": marker})
                break

    report = {
        "source": str(SOURCE),
        "output": str(OUTPUT),
        "method": "OOXML局部替换；跳过表格、图片、公式、字段；引用以真实上标run写入",
        "changed_count": len(changed),
        "changed": changed,
        "before_counts": before,
        "after_counts": after,
        "object_counts_preserved": before == after,
        "remaining_bad_position_count": len(bad),
        "remaining_bad_position_sample": bad[:80],
        "bad_superscript_count": len(superscript_bad),
        "bad_superscript_sample": superscript_bad[:20],
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
