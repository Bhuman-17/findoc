"""Additive official educational tables, partitioned by immutable Auth0 subject."""
from datetime import date,datetime
from decimal import Decimal
from sqlalchemy import String,Integer,Numeric,Date,DateTime,Boolean,Text,ForeignKeyConstraint,CheckConstraint,func
from sqlalchemy.orm import Mapped,mapped_column
from app.db.base import Base


class Portfolio(Base):
    __tablename__='portfolios'
    owner_sub:Mapped[str]=mapped_column(String(255),primary_key=True)
    portfolio_id:Mapped[int]=mapped_column(Integer,primary_key=True)
    portfolio_name:Mapped[str]=mapped_column(String(150))
    portfolio_manager:Mapped[str|None]=mapped_column(String(150))
    risk_category:Mapped[str|None]=mapped_column(String(50))
    total_value:Mapped[Decimal|None]=mapped_column(Numeric)
    benchmark_index:Mapped[str|None]=mapped_column(String(100))
    created_at:Mapped[datetime]=mapped_column(DateTime,server_default=func.now())


class PortfolioHolding(Base):
    __tablename__='portfolio_holdings'
    __table_args__=(ForeignKeyConstraint(['owner_sub','portfolio_id'],['portfolios.owner_sub','portfolios.portfolio_id']),)
    owner_sub:Mapped[str]=mapped_column(String(255),primary_key=True)
    holding_id:Mapped[int]=mapped_column(Integer,primary_key=True)
    portfolio_id:Mapped[int]=mapped_column(Integer)
    asset_name:Mapped[str|None]=mapped_column(String(150))
    asset_type:Mapped[str|None]=mapped_column(String(100))
    sector:Mapped[str|None]=mapped_column(String(100))
    allocation_percentage:Mapped[Decimal|None]=mapped_column(Numeric)
    market_value:Mapped[Decimal|None]=mapped_column(Numeric)
    last_updated:Mapped[date|None]=mapped_column(Date)


class AssetRiskLog(Base):
    __tablename__='asset_risk_logs'
    __table_args__=(CheckConstraint('risk_score BETWEEN 0 AND 100'),)
    owner_sub:Mapped[str]=mapped_column(String(255),primary_key=True)
    risk_id:Mapped[int]=mapped_column(Integer,primary_key=True)
    asset_name:Mapped[str|None]=mapped_column(String(150))
    risk_type:Mapped[str|None]=mapped_column(String(100))
    risk_score:Mapped[int|None]=mapped_column(Integer)
    risk_level:Mapped[str|None]=mapped_column(String(50))
    risk_description:Mapped[str|None]=mapped_column(Text)
    assessment_date:Mapped[date|None]=mapped_column(Date)
    escalation_flag:Mapped[bool]=mapped_column(Boolean,default=False)
    created_at:Mapped[datetime]=mapped_column(DateTime,server_default=func.now())


class MarketIndicator(Base):
    __tablename__='market_indicators'
    owner_sub:Mapped[str]=mapped_column(String(255),primary_key=True)
    indicator_id:Mapped[int]=mapped_column(Integer,primary_key=True)
    indicator_name:Mapped[str|None]=mapped_column(String(150))
    region:Mapped[str|None]=mapped_column(String(100))
    indicator_value:Mapped[Decimal|None]=mapped_column(Numeric)
    measurement_date:Mapped[date|None]=mapped_column(Date)
    trend_direction:Mapped[str|None]=mapped_column(String(50))
    created_at:Mapped[datetime]=mapped_column(DateTime,server_default=func.now())


class InvestmentDecision(Base):
    __tablename__='investment_decisions'
    __table_args__=(ForeignKeyConstraint(['owner_sub','portfolio_id'],['portfolios.owner_sub','portfolios.portfolio_id']),
                   ForeignKeyConstraint(['owner_sub','risk_assessment_reference'],['asset_risk_logs.owner_sub','asset_risk_logs.risk_id']))
    owner_sub:Mapped[str]=mapped_column(String(255),primary_key=True)
    decision_id:Mapped[int]=mapped_column(Integer,primary_key=True)
    portfolio_id:Mapped[int]=mapped_column(Integer)
    asset_name:Mapped[str|None]=mapped_column(String(150))
    decision_type:Mapped[str|None]=mapped_column(String(50))
    decision_reason:Mapped[str|None]=mapped_column(Text)
    risk_assessment_reference:Mapped[int|None]=mapped_column(Integer)
    decision_date:Mapped[date|None]=mapped_column(Date)
    approval_status:Mapped[str|None]=mapped_column(String(50))
    created_at:Mapped[datetime]=mapped_column(DateTime,server_default=func.now())
