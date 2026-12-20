"""Reviewed regression assertions: symptom, adjacent example, unchanged control."""

CASES = {}


def add(lang, issue, fix, rule, *checks):
    CASES[f"{lang}-{issue}"] = (lang, issue, fix, rule, checks)


def js(issue, fix, rule, *checks):
    add("javascript", issue, fix, rule, *checks)


js(
    512,
    "9c8692a",
    "Include prereleases at abbreviated tilde bounds",
    "s.satisfies('1.1.0-a','~1.1',opt)",
    "s.satisfies('2.0.0-pre.0','~2',opt)",
    "!s.satisfies('1.1.0-a','~1.1')",
)
js(
    557,
    "046da7f",
    "Exclude prereleases below explicit zero-major caret bounds",
    "!s.satisfies('0.2.3-alpha','^0.2.3',opt)",
    "!s.satisfies('0.0.3-alpha','^0.0.3',opt)",
    "s.satisfies('0.2.3','^0.2.3',opt)",
)
js(
    226,
    "bea6028",
    "Increment dotted prerelease identifiers without resetting the suffix",
    "s.inc('3.0.0-alpha.beta.5.4','prerelease','alpha.beta')==='3.0.0-alpha.beta.5.5'",
    "s.inc('1.0.0-dev.rc.2','prerelease','dev.rc')==='1.0.0-dev.rc.3'",
    "s.inc('1.0.0-dev.2','prerelease','dev')==='1.0.0-dev.3'",
)
js(
    757,
    "5f3ca13",
    "Recognize nested prerelease ranges",
    "s.subset('^10.2.0-beta.2','^10.2.0-beta.1')",
    "s.subset('^1.2.0-rc.3','^1.2.0-rc.1')",
    "!s.subset('^2.0.0','^1.0.0')",
)
js(
    606,
    "d588e37",
    "Report the largest changed component across prerelease and stable versions",
    "s.diff('1.7.2-1','1.8.1')==='minor'",
    "s.diff('1.4.0-1','2.3.5')==='major'",
    "s.diff('1.2.3','1.2.4')==='patch'",
)


def go(issue, fix, rule, *checks):
    add("go", issue, fix, rule, *checks)


go(
    318,
    "970f0b7",
    "Accept the Unicode minus sign",
    'valid("−12","-12")',
    'valid("−1.25","-1.25")',
    'valid("-12","-12")',
)
go(
    390,
    "fdefb63",
    "Normalize the exponent after exact rounding",
    'd("100.0").RoundUp(0).Exponent()==0',
    'd("23.00").RoundFloor(1).Exponent()==-1',
    'd("2.1").RoundUp(0).String()=="3"',
)
go(
    406,
    "fdefb63",
    "Truncate to a negative precision toward zero",
    'd("5432").Truncate(-2).String()=="5400"',
    'd("-123").Truncate(-1).String()=="-120"',
    'd("1.27").Truncate(1).String()=="1.2"',
)
go(
    420,
    "3090cc4",
    "Count digits of exact powers of ten without floating point error",
    'd("1000000000000000").NumDigits()==16',
    'd("-1000000000000000").NumDigits()==16',
    'd("1000").NumDigits()==4',
)
go(
    134,
    "f39378d",
    "Parse a fractional zero without a leading digit",
    'valid(".0","0")',
    'valid(".0e0","0")',
    'valid("0.5","0.5")',
)


def py(issue, fix, rule, *checks):
    add("python", issue, fix, rule, *checks)


py(
    515,
    "a4b7d33",
    "Equal prerelease identifiers must have equal hashes",
    "same_hash(V(1,2,3,'007'),V(1,2,3,'7'))",
    "same_hash(V(1,2,3,'alpha.007.beta'),V(1,2,3,'alpha.7.beta'))",
    "V(1,2,3,'007')==V(1,2,3,'7')",
)
py(
    484,
    "8c0a3f7",
    "Preserve undotted release candidate numbering",
    "str(V.parse('0.1.2-rc3').next_version('prerelease'))=='0.1.2-rc4'",
    "str(V.parse('1.2.3-rc9').next_version('prerelease'))=='1.2.3-rc10'",
    "str(V.parse('0.1.2-rc.3').next_version('prerelease'))=='0.1.2-rc.4'",
)
py(
    426,
    "4b03f86",
    "Preserve the subclass when replacing version fields",
    "type(Sub(1,2,3).replace(major=2)) is Sub",
    "type(Sub(2,3,4).replace(patch=5)) is Sub",
    "V(1,2,3).replace(minor=4)==V(1,4,3)",
)
py(
    529,
    "011d37a",
    "Slices containing missing version fields must raise IndexError",
    "raises(IndexError,lambda: V(1,2,3)[:4])",
    "raises(IndexError,lambda: V(1,2,3,'rc')[:5])",
    "V(1,2,3)[:3]==(1,2,3)",
)
py(
    531,
    "0358e49",
    "Reject negative fractional version components before truncation",
    "raises(ValueError,lambda: V(-0.5,2,3))",
    "raises(ValueError,lambda: V(1,2,-0.2))",
    "V(1,2,0).patch==0",
)


def java(issue, fix, rule, *checks):
    add("java", issue, fix, rule, *checks)


java(
    1092,
    "fea3a2c",
    "Escape whitespace in XML serialization",
    r'XML.escape("a\nb").equals("a&#xa;b")',
    r'XML.escape("a\tb").equals("a&#x9;b")',
    'XML.escape("a&b").equals("a&amp;b")',
)
java(
    1080,
    "5dfa60b",
    "Reject the reserved childNodes attribute in JSONML object form",
    """rejects(()->JSONML.toJSONObject("<p childNodes='x'>text</p>"))""",
    """rejects(()->JSONML.toJSONObject("<b childNodes='y'/>",true))""",
    """JSONML.toJSONObject("<p title='x'/>").getString("title").equals("x")""",
)
java(
    1082,
    "f875ab2",
    "Escape reference tokens before encoding pointer fragments",
    'new JSONPointer("/m~n").toURIFragment().equals("#/m%7E0n")',
    'JSONPointer.builder().append("a/b").build().toURIFragment().equals("#/a%7E1b")',
    'new JSONPointer("/abc").toURIFragment().equals("#/abc")',
)
java(
    1059,
    "94854a1",
    "Decode valid whitespace character references",
    r'decodes("&#10;","\n")',
    r'decodes("&#x9;","\t")',
    'decodes("&#65;","A")',
)
java(
    943,
    "b2943b8",
    "Keep the last CSV row with an empty trailing cell",
    r'CDL.toJSONArray("a,b\n1,2\n3,").length()==2',
    r'CDL.toJSONArray("a,b,c\n1,2,3\n4,5,").length()==2',
    r'CDL.toJSONArray("a,b\n1,2\n3,4\n").length()==2',
)


def ts(issue, fix, rule, name, setup, *checks):
    add(
        "typescript",
        issue,
        fix,
        rule,
        f"import {{ {name} as op }} from './src/{name}/index.js';\n" + setup,
        *checks,
    )


ts(
    3614,
    "9ac551ce5",
    "Compare interval endpoints in numeric order",
    "areIntervalsOverlapping",
    "",
    "op({start:7200000,end:10800000},{start:-1800000,end:9000000})",
    "op({start:9,end:12},{start:8,end:11})",
    "!op({start:2,end:3},{start:5,end:6})",
)
ts(
    3623,
    "0d1a22399",
    "Order timestamps of different lengths numerically",
    "isWithinInterval",
    "",
    "op(1702944000000,{start:999302400000,end:1703030400000})",
    "op(10,{start:9,end:11})",
    "!op(7,{start:2,end:3})",
)
ts(
    3885,
    "012116405",
    "Construct dates with a null reference without throwing",
    "constructFrom",
    "function valid(n:number){try{return +op(null as any,n)===n;}catch(e){if(e instanceof TypeError)return false;throw e;}}",
    "valid(1635244800000)",
    "valid(0)",
    "+op(new Date(1),2)===2",
)
ts(
    3129,
    "b15fdacc4",
    "Apply the selected rounding method exactly once",
    "roundToNearestMinutes",
    "",
    "op(new Date(2020,0,1,10,12),{nearestTo:15,roundingMethod:'floor'}).getMinutes()===0",
    "op(new Date(2020,0,1,10,24),{nearestTo:15,roundingMethod:'ceil'}).getMinutes()===30",
    "op(new Date(2020,0,1,10,15),{nearestTo:15}).getMinutes()===15",
)
ts(
    3730,
    "b1a5eb5d7",
    "Respect the date subclass when computing today",
    "isToday",
    """Date.now=()=>Date.UTC(2024,0,1,12);
class PlusTwo extends Date {
 setHours(h:number,m=0,s=0,ms=0){
   const shifted = new Date(+this+7200000);
   return this.setTime(shifted.setUTCHours(h,m,s,ms)-7200000);
 }
}""",
    "op(new PlusTwo(Date.now()))",
    "op(new PlusTwo(Date.now()-3600000))",
    "op(new Date(Date.now()))",
)
