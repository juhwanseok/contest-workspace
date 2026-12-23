"""Software-only, reproducible image-quality demonstration. No ground-truth access."""
import json,hashlib,uuid
import numpy as np
from PIL import Image,ImageFilter
from PySide6.QtCore import Qt,Signal,QTimer
from PySide6.QtGui import QImage,QPixmap
from PySide6.QtWidgets import QDialog,QVBoxLayout,QHBoxLayout,QLabel,QSlider,QComboBox,QPushButton


def transform_quality(image,brightness=1.,blur=0.,sigma=0.,seed=42):
    if not .1<=brightness<=1.5 or not 0<=blur<=4 or not 0<=sigma<=60:
        raise ValueError('영상 변형 값이 허용 범위를 벗어났습니다.')
    values=np.clip(image.astype(np.float32)*brightness,0,255).astype(np.uint8)
    if blur:values=np.array(Image.fromarray(values).filter(ImageFilter.GaussianBlur(blur)))
    if sigma:values=np.clip(values.astype(np.float32)+np.random.default_rng(seed).normal(0,sigma,values.shape),0,255).astype(np.uint8)
    return values


class QualityDemoDialog(QDialog):
    image_ready=Signal(str)
    def __init__(self,engine,source,parent=None):
        super().__init__(parent);self.engine=engine;self.source=str(source);self.original=engine.read(source);self.output=None
        self.setWindowModality(Qt.WindowModal)
        self.setWindowTitle('MetalScope · 영상 품질 변형 시연');self.resize(1000,590);self.setMinimumSize(760,480)
        layout=QVBoxLayout(self);heading=QLabel('같은 사진의 밝기·흐림·잡음을 바꿔 보기');heading.setObjectName('title');layout.addWidget(heading)
        note=QLabel('원본을 보존하고 변형본만 새 파일로 저장합니다. 이 화면은 변형 시연이며 정확도를 계산하지 않습니다.');note.setWordWrap(True);layout.addWidget(note)
        row=QHBoxLayout();self.before=QLabel();self.after=QLabel()
        for title,label in [('원본',self.before),('변형본',self.after)]:
            col=QVBoxLayout();col.addWidget(QLabel(title));label.setAlignment(Qt.AlignCenter);label.setMinimumHeight(180);col.addWidget(label,1);row.addLayout(col,1)
        layout.addLayout(row,1)
        self.brightness=QSlider(Qt.Horizontal);self.brightness.setRange(10,150);self.brightness.setValue(100)
        self.blur=QSlider(Qt.Horizontal);self.blur.setRange(0,40);self.blur.setValue(0)
        self.sigma=QComboBox()
        for value in [0,5,10,15,25,40,60]:self.sigma.addItem(str(value),value)
        self.parameters=QLabel();layout.addWidget(self.parameters)
        for title,widget in [('밝기 (%)',self.brightness),('흐림 반경 (픽셀)',self.blur),('추가 잡음 σ',self.sigma)]:
            line=QHBoxLayout();line.addWidget(QLabel(title));line.addWidget(widget,1);layout.addLayout(line)
        hint=QLabel('σ는 픽셀 밝기값의 무작위 변화 세기입니다. 화면의 측정 잡음 지표와 같지 않습니다. 같은 설정은 같은 변형본을 만듭니다.');hint.setWordWrap(True);layout.addWidget(hint)
        actions=QHBoxLayout();self.apply_btn=QPushButton('변형본으로 검사');self.apply_btn.setObjectName('primary');self.reset_btn=QPushButton('변형 초기화');actions.addWidget(self.reset_btn);actions.addStretch();actions.addWidget(self.apply_btn);layout.addLayout(actions)
        self.preview_timer=QTimer(self);self.preview_timer.setSingleShot(True);self.preview_timer.setInterval(100);self.preview_timer.timeout.connect(self.refresh)
        self.brightness.valueChanged.connect(self.schedule_preview);self.blur.valueChanged.connect(self.schedule_preview);self.sigma.currentIndexChanged.connect(self.schedule_preview)
        self.reset_btn.clicked.connect(self.reset);self.apply_btn.clicked.connect(self.save_and_inspect);self.refresh()

    def refresh(self):
        self.changed=transform_quality(self.original,self.brightness.value()/100,self.blur.value()/10,self.sigma.currentData())
        for label,image in [(self.before,self.original),(self.after,self.changed)]:
            image=np.ascontiguousarray(image);h,w=image.shape
            pix=QPixmap.fromImage(QImage(image.data,w,h,w,QImage.Format_Grayscale8).copy())
            label.setPixmap(pix.scaled(440,190,Qt.KeepAspectRatio,Qt.SmoothTransformation))
        self.parameters.setText(f'밝기 {self.brightness.value()}% / 흐림 반경 {self.blur.value()/10:.1f} / 추가 잡음 σ={self.sigma.currentData()}')

    def schedule_preview(self):self.preview_timer.start()

    def reset(self):
        self.brightness.setValue(100);self.blur.setValue(0);self.sigma.setCurrentIndex(0)

    def save_and_inspect(self):
        self.preview_timer.stop();self.refresh()
        folder=self.engine.store.base/'simulations'/uuid.uuid4().hex[:12];folder.mkdir(parents=True)
        Image.fromarray(self.original).save(folder/'original.png');Image.fromarray(self.changed).save(folder/'variant.png')
        params={'source':self.source,'source_pixel_sha256':hashlib.sha256(self.original.tobytes()).hexdigest(),
                'brightness':self.brightness.value()/100,'blur_radius':self.blur.value()/10,'added_sigma':self.sigma.currentData(),'seed':42,
                'note':'합성 변형 시연. 실제 잡음 측정값이나 정답이 아닙니다.'}
        (folder/'parameters.json').write_text(json.dumps(params,ensure_ascii=False,indent=2),encoding='utf-8')
        self.output=folder/'variant.png';self.image_ready.emit(str(self.output));self.accept()
