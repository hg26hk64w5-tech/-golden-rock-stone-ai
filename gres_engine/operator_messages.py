"""Operator messages only. Never translate CAD commands, layers or labels."""
MESSAGES = {
    'CAD_GENERATED': {'en':'Draft DXF generated; engineering review and AutoCAD acceptance remain required.',
                      'ar':'تم إنشاء DXF تجريبي؛ ما زالت المراجعة الهندسية وتجربة AutoCAD مطلوبتين.'},
    'INPUT_REJECTED': {'en':'Input rejected. Correct the reported issue and obtain approval again.',
                       'ar':'رُفضت البيانات. صحّح المشكلة المذكورة ثم أعد اعتماد البيانات.'},
    'OUTPUT_EXISTS': {'en':'This output already exists. Use a new revision or output folder.',
                      'ar':'هذا الملف موجود مسبقًا. استخدم مراجعة جديدة أو مجلد إخراج آخر.'},
    'RFI_REQUIRED': {'en':'Additional verified project information is required.',
                     'ar':'مطلوب استكمال معلومات المشروع والتحقق منها.'},
    'QA_FAILED': {'en':'DXF audit failed; no drawing was published.',
                  'ar':'لم يجتز DXF فحص البنية؛ لم يتم تسليم الرسم.'},
}

def describe(code, language='en'):
    if language not in ('ar','en'):
        raise ValueError('Supported interface languages: ar, en')
    return MESSAGES[code][language]

def run_for_operator(raw, approval_lookup, output_dir, language='en'):
    """Localized result facade; the host supplies approval_lookup, never the user."""
    from guarded_draftsman import generate
    describe('INPUT_REJECTED',language)
    try:
        result=generate(raw,approval_lookup,output_dir,language)
    except FileExistsError:
        result={'status':'OUTPUT_EXISTS','release_ready':False}
    except (ValueError,KeyError,TypeError) as error:
        result={'status':'INPUT_REJECTED','release_ready':False,'diagnostic_en':str(error)}
    if 'chain' not in result:
        from drafting_chain import build_chain
        result['chain']=build_chain(result,language)
    result['message']=describe(result['status'],language)
    result['interface_language']=language
    result['cad_language']='en'
    return result
