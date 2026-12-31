# GodvilleMonitor

Парсер заряда праноконденсатора с простыми скриптами анализа и визуализации для статьи в Мабританское научное общество. Не уверен, что это кому-то понадобится, но мы тут серьёзной наукой занимаемся, так что всё должно быть публично во благо воспроизводимости!

## Требования

- **Python 3.10+**
- **Google Chrome** - для инициализации движка
- **matplotlib>=3.10.8**
- **numpy>=2.4.2**
- **pandas>=3.0.1**
- **seaborn>=0.13.2**
- **selenium>=4.55.0**
- **statsmodels>=0.14.6**
- **scipy>=1.17.0**

## Установка

```bash
git clone https://github.com/Altybro/godvillemonitor.git
cd godvillemonitor
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # Linux/macOS
pip install -r requirements.txt
```

### Создание файла с данными (опционально)

```bash
copy account_data.example.py account_data.py   # Windows
# cp account_data.example.py account_data.py   # Linux/macOS
```

Укажите данные в файл, при его наличии в директории в окне логина автоматически задействуются данные из документа.

## Запуск мониторинга

```bash
python monitor.py
```

Инструменты анализа - в блокноте.

## Ссылки

Автор: *[Altybro](https://godville.net/gods/Altybro), кандидат апокалиптических наук Академии Седьмого конца света, кафедра прикладной энтропии*

[**Годвилль - божественная комедия**](https://godville.net/)
