def total(values):
    if not values:
        return None
    result = 0
    for v in values:
        result += v
    return result


def legacy_format(rows):
    # old report format, kept exactly as the billing export expects it
    out=[]
    for r in rows :
        out.append( "%s|%s" % (r[0],r[1]) )
    return "\n".join(out)
