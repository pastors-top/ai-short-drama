def validate_prompt_lengths(tokenizer, request):
    """Reject prompts that the image pipeline would silently truncate."""
    for key in ('prompt', 'negativePrompt'):
        encoded = tokenizer(request.get(key) or '', truncation=False, add_special_tokens=True)
        if len(encoded['input_ids']) > tokenizer.model_max_length:
            raise ValueError(f'{key} exceeds the image model CLIP token limit ({tokenizer.model_max_length}); shorten the scene or style')
