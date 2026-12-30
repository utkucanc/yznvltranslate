# Eski Paketleme Dosyaları (Legacy Build)

Bu klasördeki `.spec` dosyaları (`CeviriUygulamasi.spec`, `main_window.spec`) **eski PyInstaller yapılandırmalarıdır** ve artık bakımı yapılmamaktadır (PySide6 geçişine ve güncel bağımlılıklara göre güncellenmemiştir).

Güncel ve resmi paketleme yöntemi kök dizindeki `setup.py` (`cx_Freeze`) dosyasıdır:

```bash
python setup.py build
python setup.py portable
python setup.py bdist_msi
```
