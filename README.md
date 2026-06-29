# 💰 WealthFlow AI - Finance Planner

WealthFlow AI is a Django-based finance planner web application that helps users generate basic stock portfolio allocation suggestions based on investment amount, selected market, and risk tolerance.

This project focuses on backend development, database handling, user authentication, portfolio recommendation logic, and dynamic HTML page rendering using Django templates.

---

## 🚀 Features

* 🔐 User login-based access
* 💵 Investment amount input
* 🌍 Market selection
* 📊 Risk tolerance selection

  * Conservative / Low
  * Moderate / Medium
  * Aggressive / High
* 📈 Portfolio allocation generation
* 🗂️ Stock allocation result storage
* 🕘 Recent portfolio query history
* 🔄 Stock price handling using `yfinance`
* 🛠️ Django admin support for managing markets and stock assets

---

## 🧰 Tech Stack

* 🐍 Python
* 🌐 Django
* 🗄️ SQLite
* 🎨 HTML
* 🎨 CSS
* 🧩 Django Templates
* 📊 yfinance

---

## 📁 Project Structure

```text
finace-planner/
│
├── finance_config/        # Main Django project configuration
├── portfolio/             # Portfolio application
│   ├── models.py          # Database models
│   ├── views.py           # View logic
│   ├── engine.py          # Portfolio allocation engine
│   ├── urls.py            # App URL routing
│   └── templates/         # HTML templates
│
├── manage.py
├── .gitignore
└── README.md
```

---

## ⚙️ How It Works

1. The user logs in to the application.
2. The user enters an investment amount.
3. The user selects a market and risk profile.
4. The system checks configured active stocks.
5. The portfolio engine calculates allocation based on risk weightage.
6. The result is saved in the database.
7. The user can view recent portfolio suggestions on the dashboard.

---

## 🧠 Portfolio Allocation Logic

The project uses a simple risk-based allocation strategy.

* 🟢 Low risk gives more weight to safer stocks.
* 🟡 Medium risk balances low, medium, and high-risk stocks.
* 🔴 High risk gives more weight to aggressive stock options.

The system also prevents unaffordable stock purchases by calculating whole-share allocation and keeping the remaining amount as a cash buffer.

---

## 🛠️ Installation

Clone the repository:

```bash
git clone https://github.com/magaavelan/finace-planner.git
cd finace-planner
```

Create and activate a virtual environment:

```bash
python -m venv venv
venv\Scripts\activate
```

Install dependencies:

```bash
pip install django yfinance
```

Run migrations:

```bash
python manage.py makemigrations
python manage.py migrate
```

Create a superuser:

```bash
python manage.py createsuperuser
```

Run the development server:

```bash
python manage.py runserver
```

Open the project in your browser:

```text
http://127.0.0.1:8000/
```

---

## 🔮 Future Improvements

* 📊 Add better dashboard charts
* 🔗 Add API support using Django REST Framework
* 🤖 Add AI-based financial question answering
* 📅 Add SIP calculator
* 👤 Add user profile page
* 🚀 Add deployment support
* 🐘 Add PostgreSQL database support

---

## ⚠️ Disclaimer

This project is created for learning and portfolio purposes only. It does not provide real financial advice. Users should consult a qualified financial advisor before making investment decisions.

---

## 👨‍💻 Author

**Magaavelan**
Python Full Stack Developer
