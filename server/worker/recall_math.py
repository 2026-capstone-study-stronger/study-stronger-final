"""Bounded mathematical equivalence. Never evaluates student Python/SymPy strings."""
import ast
import json
from pathlib import Path
import re
import subprocess
import sys
import unicodedata


def normalize(value):
    # Preserve case: O/X and integration constant C have mathematical meaning.
    value=value.replace('²','^2').replace('³','^3').replace('⁴','^4')
    value=unicodedata.normalize('NFKC',value).replace('−','-').replace('×','*').replace('÷','/')
    value=value.replace('π','pi').replace('√','sqrt')
    value=re.sub(r'\s+','',value).strip('$')
    if re.fullmatch(r'[+-]?[0-9]{1,128}',value):
        return str(int(value))
    return value


def short_verdict(answer, accepted):
    if not answer.strip():
        return 'BLANK'
    left=normalize(answer)
    if any(left==normalize(value) for value in accepted):
        return 'CORRECT'
    verdicts=[]
    for value in accepted[:10]:
        try:
            result=subprocess.run([sys.executable,str(Path(__file__).resolve()),'--compare',left,normalize(value)],
                                  capture_output=True,text=True,timeout=3,check=True)
            verdicts.append(result.stdout.strip())
        except (subprocess.SubprocessError,OSError):
            verdicts.append('NEEDS_REVIEW')
    if 'CORRECT' in verdicts:
        return 'CORRECT'
    return 'INCORRECT' if verdicts and all(v=='INCORRECT' for v in verdicts) else 'NEEDS_REVIEW'


def _parse(text):
    import sympy as s
    if len(text)>160 or not re.fullmatch(r'[a-zA-Z0-9.+*/^() -]+',text):
        raise ValueError('unsupported notation')
    text=text.replace('^','**')
    # A small polynomial grammar; functions and arbitrary identifiers are rejected.
    text=re.sub(r'(\d|\))(?=[a-zA-Z(])',r'\1*',text)
    text=re.sub(r'([a-zA-Z])(?=\()',r'\1*',text)
    tree=ast.parse(text,mode='eval')
    if len(list(ast.walk(tree)))>90:
        raise ValueError('expression too large')
    def visit(node):
        if isinstance(node,ast.Constant) and type(node.value) in (int,float):
            token=ast.get_source_segment(text,node)
            if len(token)>24 or 'e' in token.lower():
                raise ValueError('number too large')
            return s.Rational(token)
        if isinstance(node,ast.Name) and node.id in ('x','y','z','a','b','c','C','pi','e'):
            return {'pi':s.pi,'e':s.E}.get(node.id,s.Symbol(node.id))
        if isinstance(node,ast.UnaryOp) and isinstance(node.op,(ast.UAdd,ast.USub)):
            v=visit(node.operand)
            return v if isinstance(node.op,ast.UAdd) else -v
        if isinstance(node,ast.BinOp):
            a,b=visit(node.left),visit(node.right)
            if isinstance(node.op,ast.Add): return a+b
            if isinstance(node.op,ast.Sub): return a-b
            if isinstance(node.op,ast.Mult): return a*b
            if isinstance(node.op,ast.Div) and not b.free_symbols and b.is_zero is False:
                return a/b
            if isinstance(node.op,ast.Pow) and b.is_Integer and abs(b)<=10 and (b>=0 or not a.free_symbols):
                if a==0 and b<=0: raise ValueError('undefined')
                return a**b
        raise ValueError('unsupported expression')
    value=visit(tree.body)
    if value.has(s.zoo,s.oo,-s.oo,s.nan):
        raise ValueError('nonfinite')
    return value


def _compare(left,right):
    import sympy as s
    try:
        a,b=_parse(left),_parse(right)
        C=s.Symbol('C')
        # An indefinite integral must retain an arbitrary additive constant.
        if C in a.free_symbols or C in b.free_symbols:
            if C not in a.free_symbols or C not in b.free_symbols:
                return 'NEEDS_REVIEW'
            if s.diff(a,C)!=1 or s.diff(b,C)!=1:
                return 'NEEDS_REVIEW'
            delta=s.expand(a-b)
            if not delta.free_symbols:
                return 'CORRECT'
        delta=s.expand(a-b)
        if delta==0:
            return 'CORRECT'
        if delta.is_number:
            return 'INCORRECT' if delta.is_zero is False else 'NEEDS_REVIEW'
        if delta.is_polynomial(*sorted(delta.free_symbols,key=str)):
            return 'INCORRECT'
    except (ValueError,SyntaxError,TypeError,RecursionError,OverflowError):
        pass
    return 'NEEDS_REVIEW'


if __name__=='__main__':
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_CPU,(2,2))
        resource.setrlimit(resource.RLIMIT_AS,(512*1024**2,512*1024**2))
    except ImportError:
        pass
    print(_compare(sys.argv[2],sys.argv[3]))
